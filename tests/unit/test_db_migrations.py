#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_db_migrations.py
# Testing: pytest tests/unit/test_db_migrations.py
# Frameworks: ruff, pytest
"""Unit-Tests für den idempotenten SQL-Migrationsmechanismus.

Die Tests verwenden ausschließlich Fakes ohne echte Datenbank.
"""

from __future__ import annotations

import contextlib
import hashlib
import shutil
from collections.abc import AsyncGenerator, Iterator, Mapping, Sequence
from pathlib import Path
from uuid import uuid4

import pytest

from services.shared.migrations import apply_migrations


class FakeMigrationConnection:
    """Fake einer asyncpg-ähnlichen Verbindung für Migrationstests."""

    def __init__(self) -> None:
        """Initialisiert leeren Versionsspeicher und Aufzeichnungslisten."""
        self.versions: set[str] = set()
        self.checksums: dict[str, str] = {}
        self.executed_sql: list[str] = []
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.fail_on_sql: str | None = None
        self._in_tx = False
        self._tx_versions: set[str] = set()
        self._tx_checksums: dict[str, str] = {}
        self._tx_sql: list[str] = []

    async def execute(self, query: str, *args: object) -> str:
        """Zeichnet SQL auf und simuliert Schema-/Insert-/Migrationsausführung."""
        sql = query.strip()
        self.calls.append((sql, args))
        target_sql = self._tx_sql if self._in_tx else self.executed_sql
        target_sql.append(sql)
        upper = sql.upper()
        if "CREATE TABLE" in upper and "SCHEMA_MIGRATIONS" in upper:
            return "CREATE TABLE"
        if "SCHEMA_MIGRATIONS" in upper and (
            upper.startswith("INSERT INTO") or upper.startswith("UPDATE")
        ):
            version, checksum = _split_version_and_checksum(sql, args)
            target_versions = self._tx_versions if self._in_tx else self.versions
            target_checksums = self._tx_checksums if self._in_tx else self.checksums
            if version:
                target_versions.add(version)
            if version and checksum:
                target_checksums[version] = checksum
            return "INSERT 0 1" if upper.startswith("INSERT") else "UPDATE 1"
        if self.fail_on_sql and self.fail_on_sql in sql:
            raise RuntimeError("simulierter Migrationsfehler")
        return "OK"

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Liefert bereits eingetragene Migrationen aus dem In-Memory-Speicher."""
        sql = query.strip()
        self.calls.append((sql, args))
        upper = sql.upper()
        if "SCHEMA_MIGRATIONS" in upper and "SELECT" in upper:
            return [
                {"version": version, "checksum": self.checksums.get(version)}
                for version in sorted(self.versions)
            ]
        return []

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncGenerator[None]:
        """Simuliert eine Transaktion mit Rollback bei Fehler."""
        if self._in_tx:
            yield
            return
        self._in_tx = True
        self._tx_versions = set()
        self._tx_checksums = {}
        self._tx_sql = []
        try:
            yield
        except Exception:
            self._tx_versions.clear()
            self._tx_checksums.clear()
            self._tx_sql.clear()
            raise
        else:
            self.versions.update(self._tx_versions)
            self.checksums.update(self._tx_checksums)
            self.executed_sql.extend(self._tx_sql)
        finally:
            self._in_tx = False


def _extract_version_from_insert(sql: str) -> str:
    """Fallback: extrahiert Version aus einem INSERT-Literal."""
    # Erwartet kein Literal im Produktivcode; nur Sicherheitsnetz für den Fake.
    if "VALUES" in sql.upper():
        tail = sql.split("VALUES", 1)[1]
        return tail.strip().strip("();'\" ")
    return ""


def _is_checksum(value: str) -> bool:
    """Erkennt eine hexadezimale SHA-256-Prüfsumme."""
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value.lower())


def _split_version_and_checksum(
    sql: str,
    args: Sequence[object],
) -> tuple[str | None, str | None]:
    """Trennt Version und optionale Prüfsumme aus den Parametern eines Schreibbefehls."""
    values = [str(arg) for arg in args]
    checksum = next((value for value in values if _is_checksum(value)), None)
    version = next((value for value in values if not _is_checksum(value)), None)
    if version is None and not values:
        version = _extract_version_from_insert(sql) or None
    return version, checksum


def _calls_matching(
    conn: FakeMigrationConnection,
    fragment: str,
) -> list[tuple[object, ...]]:
    """Liefert die Parameter aller Aufrufe, deren SQL ``fragment`` enthält."""
    return [args for sql, args in conn.calls if fragment in sql.lower()]


def _normalized(sql: str) -> str:
    """Normalisiert SQL für robuste Textvergleiche (Großschreibung, ohne Leerraum)."""
    return "".join(sql.upper().split()).replace('"', "")


def _session_column_checks(conn: FakeMigrationConnection) -> str:
    """Sammelt alle CHECK-Constraints auf der Tabelle ``sessions`` als normalisiertes SQL."""
    return " ".join(
        _normalized(sql)
        for sql in conn.executed_sql
        if "ALTERTABLESESSIONS" in _normalized(sql) and "CHECK" in sql.upper()
    )


@pytest.fixture()
def migration_dir() -> Iterator[Path]:
    """Legt ein temporäres Migrationsverzeichnis unterhalb der Git-Wurzel an."""
    root = Path(__file__).resolve().parents[2] / "tmp" / f"migrations-test-{uuid4().hex}"
    root.mkdir(parents=True, exist_ok=False)
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _write_sql(directory: Path, name: str, content: str) -> Path:
    """Schreibt eine SQL-Migrationsdatei und liefert ihren Pfad."""
    path = directory / name
    path.write_text(content, encoding="utf-8")
    return path


async def test_apply_migrations_creates_schema_table_and_applies_in_order(
    migration_dir: Path,
) -> None:
    """Beim ersten Lauf werden Tabelle angelegt und alle Dateien sortiert angewendet."""
    _write_sql(migration_dir, "002_second.sql", "SELECT 'second';")
    _write_sql(migration_dir, "001_first.sql", "SELECT 'first';")
    conn = FakeMigrationConnection()

    applied = await apply_migrations(conn, directory=migration_dir)

    assert applied == ["001_first", "002_second"]
    assert conn.versions == {"001_first", "002_second"}
    executed = "\n".join(conn.executed_sql).upper()
    assert "CREATE TABLE" in executed
    assert "SCHEMA_MIGRATIONS" in executed
    # Reihenfolge der Migrationen im Ausführungslog prüfen.
    first_idx = next(i for i, sql in enumerate(conn.executed_sql) if "first" in sql.lower())
    second_idx = next(i for i, sql in enumerate(conn.executed_sql) if "second" in sql.lower())
    assert first_idx < second_idx


async def test_apply_migrations_is_idempotent_on_second_run(migration_dir: Path) -> None:
    """Ein zweiter Lauf führt keine bereits angewendete Migration erneut aus."""
    _write_sql(migration_dir, "001_init.sql", "SELECT 'init';")
    conn = FakeMigrationConnection()

    first = await apply_migrations(conn, directory=migration_dir)
    executed_count_after_first = len(conn.executed_sql)
    second = await apply_migrations(conn, directory=migration_dir)

    assert first == ["001_init"]
    assert second == []
    # Kein erneutes Ausführen der eigentlichen Migrations-SQL.
    migration_execs = [
        sql for sql in conn.executed_sql[executed_count_after_first:] if "init" in sql.lower()
    ]
    assert migration_execs == []


async def test_apply_migrations_skips_already_recorded_version(migration_dir: Path) -> None:
    """Eine bereits eingetragene Version wird übersprungen, neue werden angewendet."""
    _write_sql(migration_dir, "001_old.sql", "SELECT 'old';")
    _write_sql(migration_dir, "002_new.sql", "SELECT 'new';")
    conn = FakeMigrationConnection()
    conn.versions.add("001_old")

    applied = await apply_migrations(conn, directory=migration_dir)

    assert applied == ["002_new"]
    assert conn.versions == {"001_old", "002_new"}
    assert not any("old" in sql.lower() for sql in conn.executed_sql if "SELECT" in sql.upper())


async def test_apply_migrations_runs_each_file_in_transaction_and_rolls_back_on_failure(
    migration_dir: Path,
) -> None:
    """Schlägt eine Migration fehl, wird ihre Version nicht eingetragen und der Fehler propagiert."""
    _write_sql(migration_dir, "001_ok.sql", "SELECT 'ok';")
    _write_sql(migration_dir, "002_broken.sql", "SELECT 'broken';")
    conn = FakeMigrationConnection()
    conn.fail_on_sql = "broken"

    with pytest.raises(RuntimeError, match="simulierter Migrationsfehler"):
        await apply_migrations(conn, directory=migration_dir)

    assert "001_ok" in conn.versions
    assert "002_broken" not in conn.versions


async def test_owner_not_null_migration_is_applied_once() -> None:
    """Migration 003 setzt fehlende Eigentümer auf admin und erzwingt NOT NULL."""
    conn = FakeMigrationConnection()

    applied = await apply_migrations(conn)

    assert "003_calculations_owner_not_null" in applied
    owner_sql = next(
        sql
        for sql in conn.executed_sql
        if "OWNER_SUB" in sql.upper() and "SET NOT NULL" in sql.upper()
    ).upper()
    assert "UPDATE CALCULATIONS" in owner_sql
    assert "ADMIN" in owner_sql
    assert "ALTER TABLE CALCULATIONS" in owner_sql
    assert owner_sql.count("SET NOT NULL") >= 2
    assert await apply_migrations(conn) == []


async def test_created_at_index_drop_migration_is_applied_once() -> None:
    """Migration 004 entfernt den ungenutzten created_at-Index idempotent."""
    conn = FakeMigrationConnection()

    applied = await apply_migrations(conn)

    assert "004_drop_calculations_created_at_index" in applied
    drop_sql = next(sql for sql in conn.executed_sql if "DROP INDEX" in sql.upper()).upper()
    assert "IDX_CALCULATIONS_CREATED_AT_DESC" in drop_sql
    assert "IF EXISTS" in drop_sql
    assert await apply_migrations(conn) == []


async def test_users_username_lower_unique_index_migration_is_applied_once() -> None:
    """Eine Migration erzwingt die Eindeutigkeit des Namens über ``lower(username)``."""
    conn = FakeMigrationConnection()

    await apply_migrations(conn)

    index_sqls = [
        sql
        for sql in conn.executed_sql
        if "UNIQUEINDEX" in "".join(sql.upper().split()).replace('"', "")
        and "LOWER(USERNAME)" in "".join(sql.upper().split()).replace('"', "")
    ]
    assert len(index_sqls) == 1
    assert "USERS" in index_sqls[0].upper()
    # Idempotenz: die Version ist eingetragen, ein zweiter Lauf führt nichts aus.
    assert await apply_migrations(conn) == []


async def test_users_username_not_empty_check_migration_is_applied_once() -> None:
    """Eine Migration erzwingt per CHECK, dass der Nutzername nicht leer ist."""
    conn = FakeMigrationConnection()

    await apply_migrations(conn)

    check_sqls = [
        sql
        for sql in conn.executed_sql
        if "ALTER TABLE USERS" in sql.upper() and "CHECK" in sql.upper()
    ]
    assert len(check_sqls) == 1
    check_sql = check_sqls[0].upper().replace('"', "")
    assert "USERNAME <> ''" in check_sql
    # Idempotenz: die Version ist eingetragen, ein zweiter Lauf führt nichts aus.
    assert await apply_migrations(conn) == []


async def test_sessions_id_hash_sha256_check_migration_is_applied_once() -> None:
    """Eine Migration erzwingt per CHECK, dass der Session-Hash ein 64-stelliger Hex-String ist."""
    conn = FakeMigrationConnection()

    await apply_migrations(conn)

    checks = _session_column_checks(conn)
    assert "ID_HASH" in checks
    # SHA-256 als Hex: genau 64 Zeichen aus dem Hex-Alphabet.
    assert "64" in checks
    assert "0-9A-F" in checks
    # Idempotenz: die Version ist eingetragen, ein zweiter Lauf führt nichts aus.
    assert await apply_migrations(conn) == []


async def test_sessions_expires_at_after_created_at_check_migration_is_applied_once() -> None:
    """Eine Migration erzwingt per CHECK, dass ``expires_at`` nach ``created_at`` liegt."""
    conn = FakeMigrationConnection()

    await apply_migrations(conn)

    checks = _session_column_checks(conn)
    assert "EXPIRES_AT>CREATED_AT" in checks
    # Idempotenz: die Version ist eingetragen, ein zweiter Lauf führt nichts aus.
    assert await apply_migrations(conn) == []


async def test_apply_migrations_takes_and_releases_advisory_lock(
    migration_dir: Path,
) -> None:
    """Vor dem Lauf wird ein Advisory Lock genommen und am Ende freigegeben."""
    _write_sql(migration_dir, "001_first.sql", "SELECT 'first';")
    conn = FakeMigrationConnection()

    await apply_migrations(conn, directory=migration_dir)

    lock_calls = _calls_matching(conn, "pg_advisory_lock")
    unlock_calls = _calls_matching(conn, "pg_advisory_unlock")
    assert len(lock_calls) == 1
    assert len(unlock_calls) == 1
    assert lock_calls[0] == unlock_calls[0]
    assert isinstance(lock_calls[0][0], int)
    lock_idx = next(i for i, (sql, _) in enumerate(conn.calls) if "pg_advisory_lock" in sql.lower())
    select_idx = next(
        i
        for i, (sql, _) in enumerate(conn.calls)
        if sql.upper().startswith("SELECT") and "SCHEMA_MIGRATIONS" in sql.upper()
    )
    migration_idx = next(i for i, (sql, _) in enumerate(conn.calls) if "first" in sql.lower())
    unlock_idx = next(
        i for i, (sql, _) in enumerate(conn.calls) if "pg_advisory_unlock" in sql.lower()
    )
    assert lock_idx < select_idx
    assert lock_idx < migration_idx < unlock_idx


async def test_apply_migrations_releases_advisory_lock_on_failure(
    migration_dir: Path,
) -> None:
    """Auch bei einer fehlgeschlagenen Migration wird der Advisory Lock freigegeben."""
    _write_sql(migration_dir, "001_broken.sql", "SELECT 'broken';")
    conn = FakeMigrationConnection()
    conn.fail_on_sql = "broken"

    with pytest.raises(RuntimeError, match="simulierter Migrationsfehler"):
        await apply_migrations(conn, directory=migration_dir)

    lock_calls = _calls_matching(conn, "pg_advisory_lock")
    unlock_calls = _calls_matching(conn, "pg_advisory_unlock")
    assert len(lock_calls) == 1
    assert len(unlock_calls) == 1
    assert lock_calls[0] == unlock_calls[0]


async def test_apply_migrations_stores_checksum(migration_dir: Path) -> None:
    """Beim Anwenden wird die SHA-256-Prüfsumme des Dateiinhalts gespeichert."""
    content = "SELECT 'init';"
    _write_sql(migration_dir, "001_init.sql", content)
    conn = FakeMigrationConnection()

    await apply_migrations(conn, directory=migration_dir)

    expected = hashlib.sha256(content.encode("utf-8")).hexdigest()
    assert conn.checksums == {"001_init": expected}


async def test_apply_migrations_aborts_on_changed_checksum(migration_dir: Path) -> None:
    """Eine bereits angewendete, inhaltlich geänderte Migration bricht den Lauf ab."""
    _write_sql(migration_dir, "001_init.sql", "SELECT 'changed';")
    conn = FakeMigrationConnection()
    conn.versions.add("001_init")
    conn.checksums["001_init"] = hashlib.sha256(b"SELECT 'original';").hexdigest()

    with pytest.raises((RuntimeError, ValueError)) as excinfo:
        await apply_migrations(conn, directory=migration_dir)

    message = str(excinfo.value).lower()
    assert "001_init" in message
    assert "checksum" in message or "prüfsumme" in message
    assert not any("changed" in sql.lower() for sql, _ in conn.calls)
    assert conn.versions == {"001_init"}


async def test_apply_migrations_backfills_missing_checksum(migration_dir: Path) -> None:
    """Bestehende Versionen ohne Prüfsumme werden nachgetragen statt abzubrechen."""
    content = "SELECT 'old';"
    _write_sql(migration_dir, "001_old.sql", content)
    conn = FakeMigrationConnection()
    conn.versions.add("001_old")

    applied = await apply_migrations(conn, directory=migration_dir)

    assert applied == []
    expected = hashlib.sha256(content.encode("utf-8")).hexdigest()
    assert conn.checksums["001_old"] == expected
    assert not any("SELECT 'old'" in sql for sql, _ in conn.calls)
