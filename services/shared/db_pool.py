#!/usr/bin/env python3
# Linting: ruff check services/shared/db_pool.py
# Testing: pytest tests/unit/test_otel_helpers.py
# Frameworks: ruff, pytest
"""Zustandsloses Zurücksetzen von PostgreSQL-Pool-Verbindungen."""

from typing import Any


async def reset_stateless_pg_connection(conn: Any) -> None:
    """Setzt den Transaktionszustand einer Pool-Verbindung bedarfsgerecht zurück.

    ``asyncpg`` führt bei jedem Zurücklegen standardmäßig
    ``SELECT pg_advisory_unlock_all(); CLOSE ALL; UNLISTEN *; RESET ALL;`` aus.
    Alle Abfragen dieses Projekts sind zustandslos, daher genügt ein einzelnes
    ``ROLLBACK`` und ausschließlich bei einer tatsächlich offenen Transaktion.
    Andernfalls entsteht kein zusätzlicher SQL-Round-Trip.

    Args:
        conn: Verbindung aus dem ``asyncpg``-Pool, die vor der Wiederverwendung
            zurückgesetzt wird.

    Returns:
        ``None``; ``asyncpg`` awaits diesen Callback vor der Wiederverwendung.
    """
    if conn.is_in_transaction():
        await conn.execute("ROLLBACK;")
