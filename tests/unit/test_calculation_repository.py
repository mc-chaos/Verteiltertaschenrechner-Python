#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_calculation_repository.py
# Testing: pytest tests/unit/test_calculation_repository.py
# Frameworks: ruff, pytest, asyncpg

"""Unit-Tests für CalculationRepository und SQLCommenter-Korrelation (TASK-57).

Geprüft werden INSERT-Vertrag (Spalten, Parameterreihenfolge, RETURNING
created_at), der SQLCommenter-``traceparent``-Präfix und die Fehlerbehandlung
bei ungültiger Datenbank-Antwort. Alle DB-Zugriffe laufen über benannte
Fake-Klassen ohne Netzwerk.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from decimal import Decimal
from types import TracebackType
from typing import Any, Final, cast
from uuid import UUID

import pytest

from services.backend.repository import CalculationRepository
from services.shared.models import SubmitCalculationCommand
from services.shared.otel import current_traceparent, sql_with_traceparent

TRACEPARENT: Final[str] = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
CREATED_AT: Final[datetime] = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)


class FakeDatabaseConnection:
    """Benannte DB-Attrappe: protokolliert fetchval und liefert eine feste Antwort."""

    def __init__(self, antwort: object = CREATED_AT) -> None:
        """Initialisiert die Attrappe mit der Antwort auf fetchval."""
        self.antwort = antwort
        self.aufrufe: list[tuple[str, tuple[object, ...]]] = []

    async def fetchval(self, query: str, *args: object) -> object:
        """Protokolliert Abfrage und Parameter und liefert die feste Antwort."""
        self.aufrufe.append((query, args))
        return self.antwort


class FakeAcquire:
    """Benannter Kontextmanager: leiht die Verbindung und meldet die Rückgabe."""

    def __init__(self, pool: FakeDatabasePool, connection: FakeDatabaseConnection) -> None:
        """Initialisiert den Kontextmanager mit Pool und Verbindung."""
        self._pool = pool
        self._connection = connection

    async def __aenter__(self) -> FakeDatabaseConnection:
        """Zählt die Entleihe und liefert die Verbindung."""
        self._pool.entliehen += 1
        return self._connection

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Zählt die Rückgabe; Ausnahmen werden nicht verschluckt."""
        self._pool.zurueckgegeben += 1
        return False


class FakeDatabasePool:
    """Benannte Pool-Attrappe: acquire() liefert einen asynchronen Kontextmanager."""

    def __init__(self, connection: FakeDatabaseConnection) -> None:
        """Initialisiert den Pool mit der zu verleihenden Verbindung."""
        self.connection = connection
        self.entliehen = 0
        self.zurueckgegeben = 0

    def acquire(self) -> AbstractAsyncContextManager[FakeDatabaseConnection]:
        """Liefert den benannten Kontextmanager für die Verbindungsentleihe."""
        return FakeAcquire(self, self.connection)


def _baue_auftrag(**felder: object) -> SubmitCalculationCommand:
    """Konstruiert den Auftrag aus Feldern; Operanden bleiben Strings (parse_operand).

    Beispiel:
        >>> _baue_auftrag(calculation_id=UUID_BEISPIEL, operand_a="1", operator="+", operand_b="2")
        SubmitCalculationCommand(...)
    """
    # Bewusst untypisierte Übergabe: Pydantic normalisiert die String-Felder.
    return SubmitCalculationCommand(**cast("dict[str, Any]", felder))


class FakeRecord:
    """Benannter Erfolgsdatensatz: Auftrag, Ergebnis und Eigentümer für die Tests."""

    def __init__(self) -> None:
        """Konstruiert den deterministischen Datensatz 12.5 + 4 = 16.5."""
        self.command = _baue_auftrag(
            calculation_id=UUID_BEISPIEL,
            operand_a="12.5",
            operator="+",
            operand_b="4",
        )
        self.result = Decimal("16.5")
        self.owner_sub = "user-1"
        self.owner_name = "Alice"


def _fester_traceparent() -> str:
    """Benannter Ersatz für current_traceparent: liefert einen gültigen W3C-Wert."""
    return TRACEPARENT


async def test_insert_fuehrt_genau_ein_fetchval_mit_korrektem_sql_aus() -> None:
    """INSERT mit allen Spalten, RETURNING created_at und korrekter Parameterreihenfolge."""
    record = FakeRecord()
    connection = FakeDatabaseConnection()
    pool = FakeDatabasePool(connection)
    repository = CalculationRepository(pool)
    created_at = await repository.insert_calculation(
        record.command, record.result, record.owner_sub, record.owner_name
    )
    assert created_at == CREATED_AT
    assert len(connection.aufrufe) == 1
    query, args = connection.aufrufe[0]
    assert "INSERT INTO calculations" in query
    for spalte in (
        "calculation_id",
        "operand_a",
        "operator",
        "operand_b",
        "result",
        "owner_sub",
        "owner_name",
    ):
        assert spalte in query
    assert "RETURNING created_at" in query
    assert args == (
        UUID(UUID_BEISPIEL),
        Decimal("12.5"),
        "+",
        Decimal("4"),
        Decimal("16.5"),
        "user-1",
        "Alice",
    )
    assert pool.entliehen == 1
    assert pool.zurueckgegeben == 1


async def test_insert_mit_aktivem_trace_traegt_sqlcommenter_praefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Bei aktivem gültigem Trace steht /*traceparent='...'*/ vor dem INSERT."""
    monkeypatch.setattr("services.shared.otel.current_traceparent", _fester_traceparent)
    monkeypatch.setattr(
        "services.backend.repository.current_traceparent", _fester_traceparent, raising=False
    )
    record = FakeRecord()
    connection = FakeDatabaseConnection()
    repository = CalculationRepository(FakeDatabasePool(connection))
    await repository.insert_calculation(
        record.command, record.result, record.owner_sub, record.owner_name
    )
    query, _ = connection.aufrufe[0]
    assert query.startswith(f"/*traceparent='{TRACEPARENT}'*/ ")
    assert "INSERT INTO calculations" in query


async def test_insert_ohne_trace_hat_keinen_praefix() -> None:
    """Ohne aktiven Trace bleibt die Abfrage ohne SQLCommenter-Präfix."""
    record = FakeRecord()
    connection = FakeDatabaseConnection()
    repository = CalculationRepository(FakeDatabasePool(connection))
    await repository.insert_calculation(
        record.command, record.result, record.owner_sub, record.owner_name
    )
    query, _ = connection.aufrufe[0]
    assert not query.startswith("/*")
    assert "traceparent" not in query


@pytest.mark.parametrize("antwort", [None, "2026-12-09T10:00:00Z"], ids=["none", "iso-string"])
async def test_nicht_datetime_wirft_runtime_error(antwort: object) -> None:
    """Liefert die DB kein datetime, wirft RuntimeError mit deutscher created_at-Meldung."""
    record = FakeRecord()
    connection = FakeDatabaseConnection(antwort=antwort)
    repository = CalculationRepository(FakeDatabasePool(connection))
    with pytest.raises(RuntimeError, match="created_at") as exc_info:
        await repository.insert_calculation(
            record.command, record.result, record.owner_sub, record.owner_name
        )
    assert "Datenbank" in str(exc_info.value)


def test_sql_with_traceparent_gueltiger_wert_erhaelt_praefix() -> None:
    """Ein gültiger W3C-Wert wird exakt als SQLCommenter-Kommentar vorangestellt."""
    assert (
        sql_with_traceparent("SELECT 1", TRACEPARENT) == f"/*traceparent='{TRACEPARENT}'*/ SELECT 1"
    )


@pytest.mark.parametrize(
    "wert",
    [
        "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7",
        TRACEPARENT.upper(),
        "00-4bf92f3577b34da6a3ce929d0e0e473-00f067aa0ba902b7-01",
        "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01-extra",
        "",
    ],
    ids=["flags-fehlen", "grossbuchstaben", "trace-id-zu-kurz", "fuenf-abschnitte", "leer"],
)
def test_sql_with_traceparent_ungueltiger_wert_bleibt_unveraendert(wert: str) -> None:
    """Ungültige traceparent-Werte lassen die SQL-Abfrage unverändert."""
    assert sql_with_traceparent("SELECT 1", wert) == "SELECT 1"


def test_sql_with_traceparent_none_ohne_aktiven_trace() -> None:
    """None (und Default) ohne aktiven Span: keine Änderung an der Abfrage."""
    assert sql_with_traceparent("SELECT 1", None) == "SELECT 1"
    assert sql_with_traceparent("SELECT 1") == "SELECT 1"


def test_current_traceparent_ohne_span_ist_leer() -> None:
    """Ohne aktiven OTel-Span liefert current_traceparent einen leeren String."""
    assert current_traceparent() == ""
