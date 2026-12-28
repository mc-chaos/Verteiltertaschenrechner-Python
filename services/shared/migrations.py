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

from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Final, Protocol

MIGRATIONS_DIR: Final[Path] = Path(__file__).resolve().parent.parent / "db" / "migrations"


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


async def apply_migrations(
    connection: MigrationConnection,
    migrations_dir: Path = MIGRATIONS_DIR,
) -> None:
    """Wendet alle ausstehenden Schema-Migrationen an.

    Der Vertrag im Detail: Die ``.sql``-Dateien in ``migrations_dir`` werden
    nach Dateinamen sortiert angewendet. Die Historie liegt in der Tabelle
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

    Beispiel:
        >>> import asyncio
        >>> asyncio.run(apply_migrations(connection))
    """
    raise NotImplementedError("TASK-57: noch nicht implementiert")
