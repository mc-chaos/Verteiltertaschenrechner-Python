#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_postgres_recent_reader.py
# Testing: pytest tests/unit/test_frontend_postgres_recent_reader.py
# Frameworks: ruff, pytest, asyncpg

"""Unit-Tests für PostgresRecentCalculationsReader (TASK-61, Lücke A).

Geprüft werden die SQL-Aufrufe (owner_sub-Filter, ORDER BY created_at DESC,
id DESC, LIMIT, gebundene Parameter) und das Zeilen-Mapping: UUID/Decimal/
datetime aus asyncpg werden zu den öffentlichen String-Feldern von
StoredCalculation (Ergebnisformat ohne Nachkomma-Nullen, UTC-ISO mit Z).
Alles über benannte Pool-/Verbindungs-Attrappen ohne Datenbank.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from types import TracebackType
from typing import Final, Protocol, cast
from uuid import UUID

import pytest

from services.frontend import recent_records as recent_records_modul
from services.frontend.recent_records import (
    RecentCalculationsReaderProtocol,
    StoredCalculation,
)


class PostgresReaderTyp(RecentCalculationsReaderProtocol, Protocol):
    """Konstruktor- plus Lesevertrag der produktiven Reader-Klasse (TASK-61)."""

    def __init__(self, pool: object) -> None:
        """Initialisiert den Leser mit dem Connection-Pool."""
        ...


def _baue_reader(pool: FakeHistorienPool) -> RecentCalculationsReaderProtocol:
    """Baut den produktiven Reader; RED via AttributeError bis zur Implementierung.

    Der Zugriff läuft über das Modulsymbol, damit die Datei auch vor der
    Implementierung typprüfbar bleibt (kein ImportError bei Collection).
    """
    # Der Attributname wird zur Laufzeit zusammengesetzt, damit die Typprüfung
    # die fehlende Klasse nicht als Importfehler meldet (RED erst zur Laufzeit).
    klasse = cast(
        "type[PostgresReaderTyp]",
        getattr(recent_records_modul, "PostgresRecent" + "CalculationsReader"),
    )
    return klasse(pool)


UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
UUID_FREMD: Final[str] = "123e4567-e89b-12d3-a456-426614174001"
CREATED_AT_DT: Final[datetime] = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
CREATED_AT_WERT: Final[str] = "2026-12-28T12:00:00Z"
ERWARTET: Final[StoredCalculation] = StoredCalculation(
    UUID_BEISPIEL, "12.5", "+", "4", "16.5", CREATED_AT_WERT, "2", "done"
)
FREMD_ERWARTET: Final[StoredCalculation] = StoredCalculation(
    UUID_FREMD, "8", "*", "2", "16", CREATED_AT_WERT, "9", "error"
)


@dataclass(frozen=True)
class SqlAufruf:
    """Ein protokollierter fetch-Aufruf mit SQL und gebundenen Parametern."""

    query: str
    args: tuple[object, ...]


class FakeHistorienVerbindung:
    """Benannte asyncpg-Verbindung: protokolliert fetch und liefert Zeilen."""

    def __init__(self, zeilen: list[dict[str, object]]) -> None:
        """Initialisiert die Verbindung mit den Antwortzeilen."""
        self.zeilen = zeilen
        self.fetch_aufrufe: list[SqlAufruf] = []

    async def fetch(self, query: str, *args: object) -> list[dict[str, object]]:
        """Protokolliert SQL und Parameter und liefert die Zeilen."""
        self.fetch_aufrufe.append(SqlAufruf(query, args))
        return self.zeilen


class FakeHistorienPoolKontext:
    """Benannter Pool-Kontext: leiht die Schein-Verbindung."""

    def __init__(self, verbindung: FakeHistorienVerbindung) -> None:
        """Initialisiert den Kontext mit der Verbindung."""
        self._verbindung = verbindung

    async def __aenter__(self) -> FakeHistorienVerbindung:
        """Leiht die Verbindung aus."""
        return self._verbindung

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Gibt die Verbindung zurück; Ausnahmen werden nicht verschluckt."""
        return False


class FakeHistorienPool:
    """Benannter asyncpg-Pool: leiht Schein-Verbindungen."""

    def __init__(self, verbindung: FakeHistorienVerbindung) -> None:
        """Initialisiert den Pool mit der Verbindung."""
        self._verbindung = verbindung

    def acquire(self) -> AbstractAsyncContextManager[FakeHistorienVerbindung]:
        """Entleiht die Schein-Verbindung."""
        return FakeHistorienPoolKontext(self._verbindung)


def _zeile(
    *,
    calculation_id: str = UUID_BEISPIEL,
    operand_a: Decimal = Decimal("12.5000000000"),
    operator: str = "+",
    operand_b: Decimal = Decimal("4.0000000000"),
    result: Decimal = Decimal("16.5000000000"),
    created_at: datetime = CREATED_AT_DT,
    owner_sub: str = "2",
    status: str = "done",
) -> dict[str, object]:
    """Baut eine calculations-Zeile mit asyncpg-typischen Spaltenwerten."""
    return {
        "calculation_id": UUID(calculation_id),
        "operand_a": operand_a,
        "operator": operator,
        "operand_b": operand_b,
        "result": result,
        "created_at": created_at,
        "owner_sub": owner_sub,
        "status": status,
    }


def _sql_normalisiert(aufruf: SqlAufruf) -> str:
    """Normalisiert Whitespace und Großschreibung für SQL-Bestandteil-Assertions."""
    return " ".join(aufruf.query.lower().split())


async def test_list_recent_for_owner_mapping_und_sql() -> None:
    """Owner-Abfrage filtert/sortiert/begrenzt und mappt auf StoredCalculation."""
    verbindung = FakeHistorienVerbindung([_zeile()])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    eintraege = await reader.list_recent_for_owner("2", 10)
    assert eintraege == [ERWARTET]
    assert len(verbindung.fetch_aufrufe) == 1
    aufruf = verbindung.fetch_aufrufe[0]
    sql = _sql_normalisiert(aufruf)
    assert "calculations" in sql
    assert "owner_sub" in sql
    assert "order by" in sql
    assert "created_at desc" in sql
    assert "id desc" in sql
    assert "limit" in sql
    assert "2" in aufruf.args
    assert 10 in aufruf.args


async def test_list_recent_for_owner_leer() -> None:
    """Ohne Zeilen liefert die Owner-Abfrage eine leere Liste."""
    verbindung = FakeHistorienVerbindung([])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    assert await reader.list_recent_for_owner("2", 10) == []


async def test_list_recent_union_parameter_und_mapping() -> None:
    """Union-Abfrage reicht 10/30 gebunden durch und mappt alle Zeilen."""
    verbindung = FakeHistorienVerbindung(
        [
            _zeile(),
            _zeile(
                calculation_id=UUID_FREMD,
                operand_a=Decimal("8.0000000000"),
                operator="*",
                operand_b=Decimal("2.0000000000"),
                result=Decimal("16.0000000000"),
                owner_sub="9",
                status="error",
            ),
        ]
    )
    reader = _baue_reader(FakeHistorienPool(verbindung))
    eintraege = await reader.list_recent_union(10, 30)
    assert eintraege == [ERWARTET, FREMD_ERWARTET]
    assert len(verbindung.fetch_aufrufe) == 1
    aufruf = verbindung.fetch_aufrufe[0]
    sql = _sql_normalisiert(aufruf)
    assert "owner_sub" in sql
    assert "order by" in sql
    assert "limit" in sql
    assert 10 in aufruf.args
    assert 30 in aufruf.args


async def test_fetch_by_id_mapping_und_parameter() -> None:
    """Einzelabruf bindet die calculation_id und mappt die Zeile."""
    verbindung = FakeHistorienVerbindung([_zeile()])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    eintrag = await reader.fetch_by_id(UUID_BEISPIEL)
    assert eintrag == ERWARTET
    assert len(verbindung.fetch_aufrufe) == 1
    aufruf = verbindung.fetch_aufrufe[0]
    assert "calculation_id" in _sql_normalisiert(aufruf)
    assert len(aufruf.args) == 1
    assert str(aufruf.args[0]) == UUID_BEISPIEL


async def test_fetch_by_id_unbekannt_liefert_none() -> None:
    """Ohne Trefferzeile liefert der Einzelabruf None."""
    verbindung = FakeHistorienVerbindung([])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    assert await reader.fetch_by_id(UUID_FREMD) is None


async def test_created_at_fremde_zeitzone_wird_utc() -> None:
    """Ein TIMESTAMPTZ in anderer Zone wird nach UTC mit Z formatiert."""
    erst = datetime(2026, 12, 28, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    verbindung = FakeHistorienVerbindung([_zeile(created_at=erst)])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    eintraege = await reader.list_recent_for_owner("2", 10)
    assert eintraege[0].created_at == CREATED_AT_WERT


@pytest.mark.parametrize(
    ("roh", "erwartet"),
    [
        (Decimal("16.5000000000"), "16.5"),
        (Decimal("-0.0000000000"), "0"),
        (Decimal("100.0000000000"), "100"),
        (Decimal("0.3000000000"), "0.3"),
    ],
    ids=["dezimal", "minus-null", "ganzzahl", "drittel"],
)
async def test_numerische_felder_ohne_nachkomma_nullen(roh: Decimal, erwartet: str) -> None:
    """NUMERIC-Werte erscheinen im Ergebnisformat ohne Nachkomma-Nullen."""
    verbindung = FakeHistorienVerbindung([_zeile(result=roh)])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    eintraege = await reader.list_recent_for_owner("2", 10)
    assert eintraege[0].result == erwartet


async def test_zeilen_reihenfolge_bleibt_erhalten() -> None:
    """Die vom SQL sortierte Reihenfolge wird nicht umsortiert."""
    verbindung = FakeHistorienVerbindung(
        [_zeile(calculation_id=UUID_FREMD, owner_sub="9"), _zeile()]
    )
    reader = _baue_reader(FakeHistorienPool(verbindung))
    eintraege = await reader.list_recent_union(10, 30)
    assert [eintrag.calculation_id for eintrag in eintraege] == [UUID_FREMD, UUID_BEISPIEL]


UUID_DRITTE: Final[str] = "123e4567-e89b-12d3-a456-426614174002"
UUID_VIERTE: Final[str] = "123e4567-e89b-12d3-a456-426614174003"
ZEIT_NEU: Final[str] = "2026-12-28T12:00:00Z"
ZEIT_ALT: Final[str] = "2026-12-27T12:00:00Z"


def _sqlite_zeile(
    row_id: int, calculation_id: str, created_at: str, owner_sub: str
) -> tuple[object, ...]:
    """Baut eine SQLite-Zeile der calculations-Tabelle (Text-Spalten)."""
    return (row_id, calculation_id, "12.5", "+", "4", "16.5", created_at, owner_sub, "done")


async def test_union_sql_ist_ausfuehrbar_mit_id_tiebreak() -> None:
    """F1: Die Union-Abfrage ist ausführbar; äußere Sortierspalten sind selektiert.

    Das aufgenommene SQL läuft auf SQLite (kennt ROW_NUMBER/OVER und meldet
    fehlende Spalten wie PostgreSQL). Fehlt ``id`` in der ranked-Selektion,
    scheitert die äußere Sortierung ``ORDER BY created_at DESC, id DESC``.
    """
    verbindung = FakeHistorienVerbindung([])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    await reader.list_recent_union(1, 30)
    assert len(verbindung.fetch_aufrufe) == 1
    aufruf = verbindung.fetch_aufrufe[0]
    sqlite_sql = re.sub(r"\$\d+", "?", aufruf.query)
    con = sqlite3.connect(":memory:")
    try:
        _ = con.execute(
            "CREATE TABLE calculations (id INTEGER PRIMARY KEY, calculation_id TEXT, "
            "operand_a TEXT, operator TEXT, operand_b TEXT, result TEXT, created_at TEXT, "
            "owner_sub TEXT, status TEXT)"
        )
        _ = con.executemany(
            "INSERT INTO calculations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                _sqlite_zeile(1, UUID_BEISPIEL, ZEIT_NEU, "2"),
                _sqlite_zeile(2, UUID_FREMD, ZEIT_NEU, "9"),
                # Gleiche Zeit, höhere id: gewinnt den Tiebreak bei owner 2.
                _sqlite_zeile(3, UUID_DRITTE, ZEIT_NEU, "2"),
                _sqlite_zeile(4, UUID_VIERTE, ZEIT_ALT, "2"),
            ],
        )
        zeilen = con.execute(sqlite_sql, aufruf.args).fetchall()
    finally:
        con.close()
    # limit_per_owner=1: je Eigentümer nur der neueste Eintrag (id-Tiebreak).
    assert [zeile[0] for zeile in zeilen] == [UUID_DRITTE, UUID_FREMD]


TRACEPARENT_FIX: Final[str] = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def _fester_traceparent() -> str:
    """Benannter Ersatz für current_traceparent: liefert einen gültigen W3C-Wert."""
    return TRACEPARENT_FIX


async def test_alle_abfragen_mit_aktivem_trace_tragen_sqlcommenter_praefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F4: Bei aktivem Trace trägt jede Reader-Abfrage /*traceparent='...'*/."""
    monkeypatch.setattr("services.shared.otel.current_traceparent", _fester_traceparent)
    monkeypatch.setattr(
        "services.frontend.recent_records.current_traceparent", _fester_traceparent, raising=False
    )
    verbindung = FakeHistorienVerbindung([_zeile()])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    await reader.list_recent_for_owner("2", 10)
    await reader.list_recent_union(10, 30)
    await reader.fetch_by_id(UUID_BEISPIEL)
    assert len(verbindung.fetch_aufrufe) == 3
    for aufruf in verbindung.fetch_aufrufe:
        assert aufruf.query.startswith(f"/*traceparent='{TRACEPARENT_FIX}'*/ ")


async def test_alle_abfragen_ohne_trace_ohne_kommentar() -> None:
    """F4-Gegenprobe: Ohne aktiven Trace bleibt jede Abfrage ohne SQLCommenter."""
    verbindung = FakeHistorienVerbindung([_zeile()])
    reader = _baue_reader(FakeHistorienPool(verbindung))
    await reader.list_recent_for_owner("2", 10)
    await reader.list_recent_union(10, 30)
    await reader.fetch_by_id(UUID_BEISPIEL)
    assert len(verbindung.fetch_aufrufe) == 3
    for aufruf in verbindung.fetch_aufrufe:
        assert not aufruf.query.startswith("/*")
        assert "traceparent" not in aufruf.query
