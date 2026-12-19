#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_db_migrations.py
# Testing: pytest tests/unit/test_db_migrations.py
# Frameworks: ruff, pytest
"""Unit-Tests für den idempotenten SQL-Migrationsmechanismus.

Die Tests verwenden ausschließlich Fakes ohne echte Datenbank.
"""

from __future__ import annotations

import contextlib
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
        self.executed_sql: list[str] = []
        self.fail_on_sql: str | None = None
        self._in_tx = False
        self._tx_versions: set[str] = set()
        self._tx_sql: list[str] = []

    async def execute(self, query: str, *args: object) -> str:
        """Zeichnet SQL auf und simuliert Schema-/Insert-/Migrationsausführung."""
        sql = query.strip()
        target_sql = self._tx_sql if self._in_tx else self.executed_sql
        target_sql.append(sql)
        upper = sql.upper()
        if "CREATE TABLE" in upper and "SCHEMA_MIGRATIONS" in upper:
            return "CREATE TABLE"
        if upper.startswith("INSERT INTO SCHEMA_MIGRATIONS"):
            version = str(args[0]) if args else _extract_version_from_insert(sql)
            if self._in_tx:
                self._tx_versions.add(version)
            else:
                self.versions.add(version)
            return "INSERT 0 1"
        if self.fail_on_sql and self.fail_on_sql in sql:
            raise RuntimeError("simulierter Migrationsfehler")
        return "OK"

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Liefert bereits eingetragene Migrationen aus dem In-Memory-Speicher."""
        del args
        upper = query.upper()
        if "SCHEMA_MIGRATIONS" in upper and "SELECT" in upper:
            return [{"version": version} for version in sorted(self.versions)]
        return []

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncGenerator[None]:
        """Simuliert eine Transaktion mit Rollback bei Fehler."""
        if self._in_tx:
            yield
            return
        self._in_tx = True
        self._tx_versions = set()
        self._tx_sql = []
        try:
            yield
        except Exception:
            self._tx_versions.clear()
            self._tx_sql.clear()
            raise
        else:
            self.versions.update(self._tx_versions)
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
