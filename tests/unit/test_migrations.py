#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_migrations.py
# Testing: pytest tests/unit/test_migrations.py
# Frameworks: ruff, pytest, asyncpg

"""Unit-Tests für Schema-Migrationen und Pool-Reset (TASK-57).

Geprüft werden der Vertrag von ``apply_migrations`` (sortierte Anwendung,
Checksummen-Historie, Advisory-Lock, Transaktionen), die echten
Migrationsdateien unter ``services/db/migrations/`` und
``reset_stateless_pg_connection``. Alle DB-Zugriffe laufen über benannte
Fake-Klassen; Testverzeichnisse liegen unter ``tmp/`` der Git-Wurzel.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from types import TracebackType
from typing import Final

import pytest

from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.migrations import MIGRATIONS_DIR, apply_migrations

PROJEKT_WURZEL: Final[Path] = Path(__file__).resolve().parents[2]
INHALT_EINS: Final[str] = "CREATE TABLE eins (id INT);"
INHALT_ZWEI: Final[str] = "CREATE TABLE zwei (id INT);"


class FakeMigrationTransaction:
    """Benannter Transaktions-Kontextmanager mit Commit-/Rollback-Protokoll.

    Beim Betreten wird der Historien-Zustand gesichert; ein Abbruch mit
    Ausnahme stellt ihn wieder her (Rollback), ein reguläres Verlassen
    committet die Änderungen.
    """

    def __init__(self, connection: FakeMigrationConnection) -> None:
        """Initialisiert die Transaktion mit der protokollierenden Verbindung."""
        self._connection = connection
        self._snapshot: dict[str, str | None] = {}

    async def __aenter__(self) -> None:
        """Sichert die Historie und protokolliert den Transaktionsbeginn."""
        self._snapshot = dict(self._connection.historie)
        self._connection.calls.append(("transaction_begin", "", ()))

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Committet oder rollt zurück; Ausnahmen werden nicht verschluckt."""
        if exc_type is None:
            self._connection.calls.append(("transaction_commit", "", ()))
        else:
            self._connection.historie.clear()
            self._connection.historie.update(self._snapshot)
            self._connection.calls.append(("transaction_rollback", "", ()))
        return False


class FakeMigrationConnection:
    """Benannte DB-Attrappe: protokolliert Aufrufe und simuliert schema_migrations.

    ``fetchval``-Abfragen auf ``schema_migrations`` werden aus dem simulierten
    Zustand beantwortet: je Version die gespeicherte Checksumme, ``None`` für
    eine fehlende Checksumme. ``INSERT``/``UPDATE`` auf die Historientabelle
    verändern den Zustand; alle anderen Abfragen (Migrationen, Locks,
    ``CREATE TABLE``) werden nur protokolliert.
    """

    def __init__(self, historie: dict[str, str | None] | None = None) -> None:
        """Initialisiert die Attrappe mit einer optionalen Migrationshistorie."""
        self.historie: dict[str, str | None] = dict(historie or {})
        self.calls: list[tuple[str, str, tuple[object, ...]]] = []

    async def fetchval(self, query: str, *args: object) -> object:
        """Beantwortet Historien-Abfragen aus dem simulierten Zustand."""
        self.calls.append(("fetchval", query, args))
        normalisiert = " ".join(query.lower().split())
        if not normalisiert.startswith("select") or "schema_migrations" not in normalisiert:
            return None
        version = next((arg for arg in args if isinstance(arg, str)), None)
        if version is None:
            return None
        if "coalesce" in normalisiert:
            return (self.historie[version] or "") if version in self.historie else None
        if "exists" in normalisiert or re.search(r"select\s+1\b", normalisiert):
            return version in self.historie
        return self.historie.get(version)

    async def execute(self, query: str, *args: object) -> object:
        """Protokolliert die Ausführung und pflegt INSERT/UPDATE der Historie."""
        self.calls.append(("execute", query, args))
        normalisiert = " ".join(query.lower().split())
        if "insert into schema_migrations" in normalisiert:
            version = args[0]
            checksumme = args[1]
            assert isinstance(version, str)
            self.historie[version] = checksumme if isinstance(checksumme, str) else None
        elif "update schema_migrations" in normalisiert:
            self._aktualisiere_checksumme(args)
        return None

    def _aktualisiere_checksumme(self, args: tuple[object, ...]) -> None:
        """Trägt eine Checksumme nach; die Parameterreihenfolge ist unerheblich."""
        erster, zweiter = args[0], args[1]
        if isinstance(erster, str) and erster in self.historie:
            version, checksumme = erster, zweiter
        else:
            version, checksumme = zweiter, erster
        assert isinstance(version, str)
        self.historie[version] = checksumme if isinstance(checksumme, str) else None

    def transaction(self) -> AbstractAsyncContextManager[None]:
        """Liefert den benannten Transaktions-Kontextmanager der Attrappe."""
        return FakeMigrationTransaction(self)


class FailingMigrationConnection(FakeMigrationConnection):
    """Benannte Fehler-Attrappe: wirft bei einer bestimmten Migrations-SQL."""

    def __init__(self, fehler_bei: str) -> None:
        """Initialisiert die Attrappe mit dem SQL-Substring, der fehlschlägt."""
        super().__init__()
        self.fehler_bei = fehler_bei

    async def execute(self, query: str, *args: object) -> object:
        """Protokolliert und wirft, sobald die Fehler-SQL ausgeführt wird."""
        await super().execute(query, *args)
        if self.fehler_bei in query:
            raise RuntimeError("Migration fehlgeschlagen (Testattrappe)")
        return None


class FakePoolConnection:
    """Benannte Pool-Attrappe für den zustandslosen Verbindungs-Reset."""

    def __init__(self, in_transaction: bool) -> None:
        """Initialisiert die Attrappe mit dem Transaktionszustand."""
        self.in_transaction = in_transaction
        self.executed: list[str] = []

    def is_in_transaction(self) -> bool:
        """Meldet den konfigurierten Transaktionszustand."""
        return self.in_transaction

    async def execute(self, query: str) -> object:
        """Protokolliert die ausgeführte Anweisung."""
        self.executed.append(query)
        return None


@pytest.fixture
def migrations_verzeichnis() -> Iterator[Path]:
    """Legt ein leeres Testverzeichnis unter tmp/ der Git-Wurzel an und räumt auf."""
    tmp_wurzel = PROJEKT_WURZEL / "tmp"
    tmp_wurzel.mkdir(exist_ok=True)
    verzeichnis = Path(tempfile.mkdtemp(prefix="task57-migrationen-", dir=tmp_wurzel))
    yield verzeichnis
    shutil.rmtree(verzeichnis, ignore_errors=True)


def _schreibe_migration(verzeichnis: Path, name: str, inhalt: str) -> None:
    """Schreibt eine Migrationsdatei mit deterministischem Inhalt."""
    (verzeichnis / name).write_text(inhalt, encoding="utf-8")


def _checksumme(inhalt: str) -> str:
    """Liefert die SHA-256-Checksumme des Dateiinhalts (UTF-8)."""
    return hashlib.sha256(inhalt.encode("utf-8")).hexdigest()


def _ausgefuehrte_sql(connection: FakeMigrationConnection) -> list[str]:
    """Liefert alle ausgeführten execute-Abfragen ohne Randwhitespace."""
    return [query.strip() for kind, query, _ in connection.calls if kind == "execute"]


def _index_der_sql(connection: FakeMigrationConnection, inhalt: str) -> int:
    """Liefert den Aufrufindex, an dem die Migrations-SQL ausgeführt wurde."""
    return next(
        i
        for i, (kind, query, _) in enumerate(connection.calls)
        if kind == "execute" and query.strip() == inhalt.strip()
    )


def _lock_index(connection: FakeMigrationConnection) -> int:
    """Liefert den Aufrufindex von pg_advisory_lock."""
    return next(
        i for i, (_, query, _) in enumerate(connection.calls) if "pg_advisory_lock" in query
    )


def _unlock_index(connection: FakeMigrationConnection) -> int:
    """Liefert den Aufrufindex von pg_advisory_unlock."""
    return next(
        i for i, (_, query, _) in enumerate(connection.calls) if "pg_advisory_unlock" in query
    )


def _normalisiere_sql(sql: str) -> str:
    """Normalisiert SQL für Inhaltsprüfungen: Kleinschreibung, ein Leerzeichen."""
    return " ".join(sql.lower().split())


def _lies_migration(name: str) -> str:
    """Liest eine echte Migrationsdatei aus services/db/migrations/."""
    return (MIGRATIONS_DIR / name).read_text(encoding="utf-8")


async def test_ausstehende_migrationen_werden_sortiert_angewendet(
    migrations_verzeichnis: Path,
) -> None:
    """.sql-Dateien laufen sortiert; Nicht-.sql-Dateien werden ignoriert."""
    _schreibe_migration(migrations_verzeichnis, "002_zweite.sql", INHALT_ZWEI)
    _schreibe_migration(migrations_verzeichnis, "001_erste.sql", INHALT_EINS)
    _schreibe_migration(migrations_verzeichnis, "hinweise.txt", "keine Migration")
    connection = FakeMigrationConnection()
    await apply_migrations(connection, migrations_verzeichnis)
    ausgefuehrt = _ausgefuehrte_sql(connection)
    assert ausgefuehrt.index(INHALT_EINS) < ausgefuehrt.index(INHALT_ZWEI)
    assert "keine Migration" not in ausgefuehrt
    assert connection.historie == {
        "001_erste": _checksumme(INHALT_EINS),
        "002_zweite": _checksumme(INHALT_ZWEI),
    }


async def test_leeres_verzeichnis_ist_unkritisch(migrations_verzeichnis: Path) -> None:
    """Ein leeres Migrationsverzeichnis wirft keinen Fehler und ändert nichts."""
    connection = FakeMigrationConnection()
    await apply_migrations(connection, migrations_verzeichnis)
    assert connection.historie == {}


async def test_jede_migration_laeuft_in_eigener_transaktion(
    migrations_verzeichnis: Path,
) -> None:
    """Jede Migration samt Historien-INSERT liegt in einer eigenen Transaktion."""
    _schreibe_migration(migrations_verzeichnis, "001_erste.sql", INHALT_EINS)
    _schreibe_migration(migrations_verzeichnis, "002_zweite.sql", INHALT_ZWEI)
    connection = FakeMigrationConnection()
    await apply_migrations(connection, migrations_verzeichnis)
    begins = [i for i, (kind, _, _) in enumerate(connection.calls) if kind == "transaction_begin"]
    commits = [i for i, (kind, _, _) in enumerate(connection.calls) if kind == "transaction_commit"]
    assert len(begins) == 2
    assert len(commits) == 2
    fenster = list(zip(begins, commits, strict=True))
    inserts = [
        i
        for i, (kind, query, _) in enumerate(connection.calls)
        if kind == "execute" and "insert into schema_migrations" in query.lower()
    ]
    assert len(inserts) == 2
    for index in (_index_der_sql(connection, INHALT_EINS), _index_der_sql(connection, INHALT_ZWEI)):
        assert any(start < index < ende for start, ende in fenster)
    for index in inserts:
        assert any(start < index < ende for start, ende in fenster)


async def test_bereits_angewandte_version_wird_nicht_erneut_ausgefuehrt(
    migrations_verzeichnis: Path,
) -> None:
    """Gleiche Checksumme: Die Migration wird nicht erneut ausgeführt."""
    _schreibe_migration(migrations_verzeichnis, "001_erste.sql", INHALT_EINS)
    connection = FakeMigrationConnection({"001_erste": _checksumme(INHALT_EINS)})
    await apply_migrations(connection, migrations_verzeichnis)
    assert INHALT_EINS not in _ausgefuehrte_sql(connection)
    assert connection.historie == {"001_erste": _checksumme(INHALT_EINS)}


async def test_geaenderte_checksumme_bricht_ab(migrations_verzeichnis: Path) -> None:
    """Abweichende Checksumme: deutsche Meldung mit Version, keine weitere Migration."""
    _schreibe_migration(migrations_verzeichnis, "001_erste.sql", INHALT_EINS)
    _schreibe_migration(migrations_verzeichnis, "002_zweite.sql", INHALT_ZWEI)
    connection = FakeMigrationConnection({"001_erste": "veraltete-checksumme"})
    with pytest.raises((RuntimeError, ValueError)) as exc_info:
        await apply_migrations(connection, migrations_verzeichnis)
    meldung = str(exc_info.value)
    assert "001_erste" in meldung
    assert "checksumme" in meldung.lower()
    assert INHALT_ZWEI not in _ausgefuehrte_sql(connection)
    assert "002_zweite" not in connection.historie


@pytest.mark.parametrize("gespeichert", [None, ""], ids=["none", "leer"])
async def test_fehlende_checksumme_wird_nachgetragen(
    migrations_verzeichnis: Path, gespeichert: str | None
) -> None:
    """Angewandte Version ohne Checksumme: nachtragen statt erneut ausführen."""
    _schreibe_migration(migrations_verzeichnis, "001_erste.sql", INHALT_EINS)
    _schreibe_migration(migrations_verzeichnis, "002_zweite.sql", INHALT_ZWEI)
    connection = FakeMigrationConnection({"001_erste": gespeichert})
    await apply_migrations(connection, migrations_verzeichnis)
    assert INHALT_EINS not in _ausgefuehrte_sql(connection)
    assert connection.historie["001_erste"] == _checksumme(INHALT_EINS)
    assert connection.historie["002_zweite"] == _checksumme(INHALT_ZWEI)


async def test_fehler_rollt_transaktion_zurueck_und_propagiert(
    migrations_verzeichnis: Path,
) -> None:
    """Fehler in einer Migration: Rollback, kein Eintrag, Ausnahme propagiert."""
    _schreibe_migration(migrations_verzeichnis, "001_erste.sql", INHALT_EINS)
    _schreibe_migration(migrations_verzeichnis, "002_zweite.sql", INHALT_ZWEI)
    connection = FailingMigrationConnection(fehler_bei=INHALT_EINS)
    with pytest.raises(RuntimeError, match="Migration fehlgeschlagen"):
        await apply_migrations(connection, migrations_verzeichnis)
    assert "001_erste" not in connection.historie
    assert "002_zweite" not in connection.historie
    assert any(kind == "transaction_rollback" for kind, _, _ in connection.calls)
    assert _lock_index(connection) < _unlock_index(connection)


async def test_advisory_lock_umgibt_den_lauf(migrations_verzeichnis: Path) -> None:
    """pg_advisory_lock vor der ersten Migration, pg_advisory_unlock danach."""
    _schreibe_migration(migrations_verzeichnis, "001_erste.sql", INHALT_EINS)
    connection = FakeMigrationConnection()
    await apply_migrations(connection, migrations_verzeichnis)
    lock = _lock_index(connection)
    unlock = _unlock_index(connection)
    assert lock < _index_der_sql(connection, INHALT_EINS) < unlock
    assert sum("pg_advisory_unlock" in query for _, query, _ in connection.calls) == 1


async def test_ensure_schema_legt_schema_migrations_an(migrations_verzeichnis: Path) -> None:
    """CREATE TABLE IF NOT EXISTS schema_migrations mit Version, applied_at, checksum."""
    connection = FakeMigrationConnection()
    await apply_migrations(connection, migrations_verzeichnis)
    create = next(
        query
        for kind, query, _ in connection.calls
        if kind == "execute" and "create table" in query.lower()
    )
    normalisiert = _normalisiere_sql(create)
    assert "create table if not exists schema_migrations" in normalisiert
    assert "version" in normalisiert
    assert "applied_at timestamptz" in normalisiert
    assert "default now()" in normalisiert
    assert "checksum" in normalisiert


def test_migrationsdateien_sind_vorhanden_sortiert_und_ohne_platzhalter() -> None:
    """000, 001, 003, 004 sind vorhanden, sortiert und frei von Platzhaltern."""
    namen = sorted(path.name for path in MIGRATIONS_DIR.glob("*.sql"))
    erwartet = [
        "000_calculations_base.sql",
        "001_calculations_owner_status.sql",
        "003_calculations_owner_not_null.sql",
        "004_drop_calculations_created_at_index.sql",
    ]
    assert all(name in namen for name in erwartet)
    praefixe = [name[:3] for name in namen]
    assert praefixe == sorted(praefixe)
    for name in erwartet:
        assert "noch nicht implementiert" not in _lies_migration(name)


def test_migration_000_legt_calculations_an() -> None:
    """000: calculations mit UUID, NUMERIC-Spalten, created_at und chk_no_div_zero."""
    sql = _normalisiere_sql(_lies_migration("000_calculations_base.sql"))
    assert "create table if not exists calculations" in sql
    assert re.search(r"\bid\s+bigserial", sql)
    assert re.search(r"calculation_id\s+uuid", sql)
    assert re.search(r"operand_a\s+numeric\(24,\s*10\)", sql)
    assert "operator" in sql
    assert re.search(r"operand_b\s+numeric\(24,\s*10\)", sql)
    assert re.search(r"result\s+numeric\(36,\s*10\)", sql)
    assert re.search(r"created_at\s+timestamptz", sql)
    assert "chk_no_div_zero" in sql


def test_migration_001_ergaenzt_owner_und_status() -> None:
    """001: owner_sub/owner_name/status, Status-CHECK und Owner-Index."""
    sql = _normalisiere_sql(_lies_migration("001_calculations_owner_status.sql"))
    assert "owner_sub" in sql
    assert "owner_name" in sql
    assert "status" in sql
    assert "chk_calculations_status" in sql
    for wert in ("'done'", "'error'", "'timeout'"):
        assert wert in sql
    assert "idx_calculations_owner_created_at_desc" in sql
    assert re.search(r"\(owner_sub,\s*created_at\s+desc,\s*id\s+desc\)", sql)


def test_migration_003_setzt_owner_not_null() -> None:
    """003: owner_sub und owner_name werden final NOT NULL."""
    sql = _normalisiere_sql(_lies_migration("003_calculations_owner_not_null.sql"))
    assert re.search(r"alter\s+column\s+owner_sub\s+set\s+not\s+null", sql)
    assert re.search(r"alter\s+column\s+owner_name\s+set\s+not\s+null", sql)


def test_migration_004_entfernt_alten_index() -> None:
    """004: DROP INDEX IF EXISTS idx_calculations_created_at_desc."""
    sql = _normalisiere_sql(_lies_migration("004_drop_calculations_created_at_index.sql"))
    assert "drop index if exists idx_calculations_created_at_desc" in sql


async def test_reset_rollt_offene_transaktion_zurueck() -> None:
    """Aktive Transaktion: genau ein ROLLBACK wird ausgeführt."""
    connection = FakePoolConnection(in_transaction=True)
    await reset_stateless_pg_connection(connection)
    assert connection.executed == ["ROLLBACK"]


async def test_reset_ohne_transaktion_fuehrt_nichts_aus() -> None:
    """Keine aktive Transaktion: es wird keine Anweisung ausgeführt."""
    connection = FakePoolConnection(in_transaction=False)
    await reset_stateless_pg_connection(connection)
    assert connection.executed == []
