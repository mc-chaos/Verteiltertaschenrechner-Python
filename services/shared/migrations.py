#!/usr/bin/env python3
# Linting: ruff check services/shared/migrations.py
# Testing: pytest tests/unit/test_db_migrations.py
# Frameworks: ruff, pytest
"""Idempotenter SQL-Migrationsmechanismus für PostgreSQL.

Die Migrationen liegen als ``*.sql``-Dateien in ``services/db/migrations`` und
werden in lexikographischer Reihenfolge genau einmal angewendet.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Protocol

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "db" / "migrations"

_CREATE_SCHEMA_MIGRATIONS = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

_SELECT_APPLIED = "SELECT version FROM schema_migrations"
_INSERT_VERSION = "INSERT INTO schema_migrations (version) VALUES ($1)"


class MigrationConnection(Protocol):
    """Minimaler Protokolltyp für eine asyncpg-ähnliche Verbindung."""

    async def execute(self, query: str, *args: object) -> object:
        """Führt eine SQL-Anweisung aus."""
        ...

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Führt eine Abfrage aus und liefert zeilenähnliche Mappings."""
        ...

    def transaction(self) -> AbstractAsyncContextManager[object]:
        """Öffnet eine Transaktion als asynchronen Kontextmanager."""
        ...


async def apply_migrations(
    conn: MigrationConnection,
    directory: Path = MIGRATIONS_DIR,
) -> list[str]:
    """Wendet noch nicht eingetragene SQL-Migrationen idempotent an.

    Args:
        conn: Datenbankverbindung mit ``execute``/``fetch``/``transaction``.
        directory: Verzeichnis mit ``*.sql``-Migrationsdateien.

    Returns:
        Liste der neu angewendeten Versionsnamen (Dateistamm ohne ``.sql``).
    """
    await conn.execute(_CREATE_SCHEMA_MIGRATIONS)
    rows = await conn.fetch(_SELECT_APPLIED)
    applied = {str(row["version"]) for row in rows}

    newly_applied: list[str] = []
    paths = await asyncio.to_thread(lambda: sorted(directory.glob("*.sql")))
    for path in paths:
        version = path.stem
        if version in applied:
            continue
        sql = await asyncio.to_thread(path.read_text, encoding="utf-8")
        async with conn.transaction():
            await conn.execute(sql)
            await conn.execute(_INSERT_VERSION, version)
        newly_applied.append(version)
    return newly_applied


async def ensure_schema(
    conn: MigrationConnection,
    directory: Path = MIGRATIONS_DIR,
) -> list[str]:
    """Stellt sicher, dass alle vorhandenen SQL-Migrationen angewendet sind.

    Dünne Hülle um :func:`apply_migrations` für Aufrufer, die beim Start nur
    ein aktuelles Schema brauchen (z. B. den Backend-Lifespan).

    Args:
        conn: Datenbankverbindung mit ``execute``/``fetch``/``transaction``.
        directory: Verzeichnis mit ``*.sql``-Migrationsdateien.

    Returns:
        Liste der neu angewendeten Versionsnamen (Dateistamm ohne ``.sql``).
    """
    return await apply_migrations(conn, directory)
