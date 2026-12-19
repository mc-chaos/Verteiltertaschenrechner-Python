#!/usr/bin/env python3
# Linting: ruff check services/shared/migrations.py
# Testing: pytest tests/unit/test_db_migrations.py
# Frameworks: ruff, pytest
"""Idempotenter SQL-Migrationsmechanismus für PostgreSQL.

Die Migrationen liegen als ``*.sql``-Dateien in ``services/db/migrations`` und
werden in lexikographischer Reihenfolge genau einmal angewendet. Ein Advisory
Lock serialisiert parallele Läufe, und eine SHA-256-Prüfsumme je Migration
erkennt nachträglich veränderte Dateien.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Protocol

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "db" / "migrations"

# Stabiler Schlüssel für den Advisory Lock; alle Instanzen müssen denselben Wert nutzen.
_MIGRATION_LOCK_KEY = 0x5F1D_3A21

_ACQUIRE_MIGRATION_LOCK = "SELECT pg_advisory_lock($1)"
_RELEASE_MIGRATION_LOCK = "SELECT pg_advisory_unlock($1)"

_CREATE_SCHEMA_MIGRATIONS = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

_ADD_CHECKSUM_COLUMN = "ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum TEXT"

_SELECT_APPLIED = "SELECT version, checksum FROM schema_migrations"
_INSERT_VERSION = "INSERT INTO schema_migrations (version, checksum) VALUES ($1, $2)"
_UPDATE_CHECKSUM = "UPDATE schema_migrations SET checksum = $1 WHERE version = $2"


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

    Der Lauf hält während der gesamten Dauer einen Advisory Lock, damit sich
    parallele Prozesse nicht überholen. Bereits angewendete Migrationen werden
    über ihre SHA-256-Prüfsumme geprüft: fehlt sie (Altbestand), wird sie
    nachgetragen; weicht sie ab, bricht der Lauf mit einem Fehler ab.

    Args:
        conn: Datenbankverbindung mit ``execute``/``fetch``/``transaction``.
        directory: Verzeichnis mit ``*.sql``-Migrationsdateien.

    Returns:
        Liste der neu angewendeten Versionsnamen (Dateistamm ohne ``.sql``).
    """
    await conn.execute(_ACQUIRE_MIGRATION_LOCK, _MIGRATION_LOCK_KEY)
    try:
        await conn.execute(_CREATE_SCHEMA_MIGRATIONS)
        await conn.execute(_ADD_CHECKSUM_COLUMN)
        rows = await conn.fetch(_SELECT_APPLIED)
        applied: dict[str, str | None] = {}
        for row in rows:
            stored = row.get("checksum")
            applied[str(row["version"])] = None if stored is None else str(stored)

        paths = await asyncio.to_thread(lambda: sorted(directory.glob("*.sql")))
        contents: dict[str, tuple[str, str]] = {}
        for path in paths:
            sql = await asyncio.to_thread(path.read_text, encoding="utf-8")
            checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
            contents[path.stem] = (sql, checksum)

        # Vorhandene Einträge prüfen bzw. fehlende Prüfsummen nachtragen.
        for version, (_sql, checksum) in contents.items():
            if version not in applied:
                continue
            stored = applied[version]
            if stored is None:
                await conn.execute(_UPDATE_CHECKSUM, checksum, version)
                applied[version] = checksum
            elif stored != checksum:
                raise RuntimeError(
                    f"Prüfsumme der bereits angewendeten Migration {version!r} weicht ab "
                    f"(gespeichert: {stored}, aktuell: {checksum}). "
                    "Eine angewendete Migration darf nicht nachträglich verändert werden."
                )

        newly_applied: list[str] = []
        for version, (sql, checksum) in contents.items():
            if version in applied:
                continue
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute(_INSERT_VERSION, version, checksum)
            newly_applied.append(version)
        return newly_applied
    finally:
        await conn.execute(_RELEASE_MIGRATION_LOCK, _MIGRATION_LOCK_KEY)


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
