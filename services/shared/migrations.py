#!/usr/bin/env python3
# Linting: ruff check services/shared/migrations.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, asyncpg

"""Schema-Migrationen für PostgreSQL.

Das Modul wendet sortierte ``.sql``-Dateien aus dem Migrationsverzeichnis in
der Reihenfolge ihres Dateinamens an und führt die Historie in der Tabelle
``schema_migrations``. Ein Advisory-Lock serialisiert gleichzeitige Läufe,
SHA-256-Checksummen erkennen nachträgliche Änderungen bereits angewendeter
Migrationen.
"""

from __future__ import annotations

import asyncio
import hashlib
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Final, Protocol

MIGRATIONS_DIR: Final[Path] = Path(__file__).resolve().parent.parent / "db" / "migrations"

_MIGRATION_LOCK_KEY: Final[int] = 727_241

_CREATE_SCHEMA_SQL: Final[str] = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version TEXT PRIMARY KEY, "
    "applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), "
    "checksum TEXT)"
)

_SELECT_CHECKSUM_SQL: Final[str] = (
    "SELECT COALESCE(checksum, '') FROM schema_migrations WHERE version = $1"
)

_INSERT_HISTORY_SQL: Final[str] = (
    "INSERT INTO schema_migrations (version, checksum) VALUES ($1, $2)"
)

_UPDATE_CHECKSUM_SQL: Final[str] = "UPDATE schema_migrations SET checksum = $1 WHERE version = $2"


class MigrationConnection(Protocol):
    """Struktureller Vertrag für die für Migrationen nötige DB-Verbindung.

    Implementierungen sind üblicherweise ``asyncpg.Connection``-Instanzen; das
    Protokoll beschränkt sich auf die für ``apply_migrations`` nötigen
    Operationen.
    """

    async def fetchval(self, query: str, *args: object) -> object:
        """Führt eine Abfrage aus und liefert den ersten Wert der ersten Zeile.

        Args:
            query: Die auszuführende SQL-Abfrage.
            *args: Optionale gebundene Parameter.

        Returns:
            Den ersten Spaltenwert der ersten Zeile oder ``None``.
        """
        ...

    async def execute(self, query: str, *args: object) -> object:
        """Führt eine SQL-Anweisung aus.

        Args:
            query: Die auszuführende SQL-Anweisung.
            *args: Optionale gebundene Parameter.

        Returns:
            Das Ergebnis der Ausführung (meist ``None``).
        """
        ...

    def transaction(self) -> AbstractAsyncContextManager[None]:
        """Öffnet einen asynchronen Transaktionskontext.

        Returns:
            Einen asynchronen Kontextmanager, der die Transaktion beim Betreten
            beginnt und beim Verlassen committet beziehungsweise zurückrollt.
        """
        ...


async def _read_migration_files(migrations_dir: Path) -> list[tuple[str, str]]:
    """Liest die sortierten ``.sql``-Dateien als ``(Version, Inhalt)``-Paare.

    Die blockierenden Dateisystemzugriffe laufen in einem Thread, damit sie den
    Event-Loop nicht anhalten.

    Args:
        migrations_dir: Das Verzeichnis mit den ``.sql``-Migrationsdateien.

    Returns:
        Die nach Dateinamen sortierten Paare aus Versionsbezeichner (Stamm des
        Dateinamens) und Dateiinhalt.
    """

    def _lesen() -> list[tuple[str, str]]:
        return [
            (path.stem, path.read_text(encoding="utf-8"))
            for path in sorted(migrations_dir.glob("*.sql"))
        ]

    return await asyncio.to_thread(_lesen)


async def apply_migrations(
    connection: MigrationConnection,
    migrations_dir: Path = MIGRATIONS_DIR,
) -> None:
    """Wendet alle ausstehenden Schema-Migrationen an.

    Die ``.sql``-Dateien in ``migrations_dir`` werden nach Dateinamen sortiert
    angewendet. Die Historie liegt in der Tabelle
    ``schema_migrations(version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT
    NULL DEFAULT NOW(), checksum TEXT)``. Ein Advisory-Lock serialisiert
    gleichzeitige Läufe und wird im ``finally``-Block wieder freigegeben. Jede
    neue Migration läuft in einer eigenen Transaktion. Zu jeder bereits
    angewendeten Migration wird eine SHA-256-Checksumme geprüft: Eine
    Abweichung bricht mit einer deutschen Meldung ab, eine fehlende Checksumme
    wird nachgetragen.

    Args:
        connection: Die für die Migrationen verwendete DB-Verbindung.
        migrations_dir: Das Verzeichnis mit den ``.sql``-Migrationsdateien.

    Raises:
        RuntimeError: Wenn die Checksumme einer bereits angewendeten Migration
            nicht zum aktuellen Dateiinhalt passt.
    """
    await connection.execute(f"SELECT pg_advisory_lock({_MIGRATION_LOCK_KEY})")
    try:
        await connection.execute(_CREATE_SCHEMA_SQL)
        for version, content in await _read_migration_files(migrations_dir):
            checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
            existing = await connection.fetchval(_SELECT_CHECKSUM_SQL, version)
            if existing is None:
                async with connection.transaction():
                    await connection.execute(content)
                    await connection.execute(_INSERT_HISTORY_SQL, version, checksum)
            elif existing == "":
                await connection.execute(_UPDATE_CHECKSUM_SQL, checksum, version)
            elif existing != checksum:
                raise RuntimeError(
                    f"Migration {version}: Die Checksumme weicht von der "
                    "bereits angewendeten Version ab."
                )
    finally:
        await connection.execute(f"SELECT pg_advisory_unlock({_MIGRATION_LOCK_KEY})")
