#!/usr/bin/env python3
# Linting: ruff check services/shared/db_pool.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, asyncpg

"""Zustandslose PostgreSQL-Verbindungen für den Pool-Reset.

Bevor eine Verbindung in den ``asyncpg``-Pool zurückgegeben wird, muss sie
wieder in einen sauberen Zustand versetzt werden. Eine offene Transaktion wird
mit ``ROLLBACK`` beendet; eine bereits zustandslose Verbindung bleibt
unverändert.
"""

from typing import Protocol


class PoolConnection(Protocol):
    """Struktureller Vertrag für eine ``asyncpg``-Poolverbindung.

    Implementierungen sind üblicherweise ``asyncpg.Connection``-Instanzen; das
    Protokoll beschränkt sich auf die für den Reset benötigten Methoden.
    """

    def is_in_transaction(self) -> bool:
        """Meldet, ob auf der Verbindung gerade eine Transaktion aktiv ist.

        Returns:
            ``True``, wenn eine Transaktion begonnen und noch nicht
            abgeschlossen wurde, sonst ``False``.
        """
        ...

    async def execute(self, query: str) -> object:
        """Führt eine SQL-Anweisung ohne gebundene Parameter aus.

        Args:
            query: Die auszuführende SQL-Anweisung (hier ``ROLLBACK``).

        Returns:
            Das Ergebnis der Ausführung (für ``ROLLBACK`` ``None``).
        """
        ...


async def reset_stateless_pg_connection(connection: PoolConnection) -> None:
    """Versetzt eine Poolverbindung in einen zustandslosen Zustand.

    Ist auf der Verbindung eine Transaktion aktiv, wird ``ROLLBACK``
    ausgeführt; andernfalls geschieht nichts. Die Funktion wird beim
    Zurückgeben einer Verbindung in den ``asyncpg``-Pool aufgerufen.

    Args:
        connection: Die zurückzusetzende ``asyncpg``-Poolverbindung.

    Beispiel:
        >>> import asyncio
        >>> from services.shared.db_pool import PoolConnection
        >>> class _FakeConnection:
        ...     def is_in_transaction(self) -> bool:
        ...         return False
        ...     async def execute(self, query: str) -> object:
        ...         return None
        >>> asyncio.run(reset_stateless_pg_connection(_FakeConnection()))
    """
    if connection.is_in_transaction():
        await connection.execute("ROLLBACK")
