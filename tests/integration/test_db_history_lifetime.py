#!/usr/bin/env python3
# Linting: ruff check tests/integration/test_db_history_lifetime.py
# Testing: pytest tests/integration/test_db_history_lifetime.py
# Frameworks: ruff, pytest, asyncpg
"""Integrationstest: Berechnungshistorie überlebt das Löschen eines Kontos.

Der Test läuft nur, wenn ``CALC_TEST_DATABASE_URL`` gesetzt ist (ein
Warden-Skript startet dafür später einen Wegwerf-Postgres). Er prüft die
Entscheidung aus TASK-37.4 DB4 AC #2: ``calculations.owner_sub`` hat bewusst
keinen Fremdschlüssel auf ``users``; wird eine ``users``-Zeile gelöscht, bleiben
die zugehörigen Berechnungen erhalten und sind weiterhin über die
Admin-Historienabfrage sichtbar.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from decimal import Decimal
from typing import Protocol, cast
from uuid import uuid4

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import pytest

from services.frontend.recent_records import DatabasePool, RecentCalculationsReader
from services.shared.migrations import ensure_schema

_DATABASE_URL_ENV = "CALC_TEST_DATABASE_URL"


class _DbConnection(DatabasePool, Protocol):
    """Typisierte Sicht auf eine asyncpg-Verbindung ohne Stubs."""

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Führt eine Abfrage aus und liefert zeilenähnliche Mappings."""
        ...

    async def fetchval(self, query: str, *args: object) -> object:
        """Führt eine Abfrage aus und liefert den ersten Wert."""
        ...

    async def execute(self, query: str, *args: object) -> str:
        """Führt ein Statement aus und liefert den Statusstring."""
        ...

    def transaction(self) -> AbstractAsyncContextManager[object]:
        """Öffnet eine Transaktion als asynchronen Kontextmanager."""
        ...

    async def close(self) -> None:
        """Schließt die Verbindung."""
        ...


@pytest.fixture()
async def connection() -> AsyncIterator[_DbConnection]:
    """Öffnet eine asyncpg-Verbindung zur Wegwerf-DB aus der Umgebungsvariable."""
    dsn = os.environ.get(_DATABASE_URL_ENV)
    if not dsn:
        pytest.skip(f"{_DATABASE_URL_ENV} ist nicht gesetzt; Wegwerf-Postgres fehlt.")
    raw: object = await asyncpg.connect(  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        dsn
    )
    conn = cast(_DbConnection, raw)
    try:
        yield conn
    finally:
        await conn.close()


async def test_calculations_survive_user_deletion_and_stay_in_admin_history(
    connection: _DbConnection,
) -> None:
    """Nach dem Löschen der users-Zeile bleibt die Berechnung samt Admin-Historie."""
    await ensure_schema(connection)

    username = f"prover-history-{uuid4().hex}"
    calculation_id = uuid4()
    owner_name = username

    rows = await connection.fetch(
        "INSERT INTO users (username, password_hash, role) "
        "VALUES ($1, 'not-a-real-hash', 'user') RETURNING id",
        username,
    )
    user_id = int(str(rows[0]["id"]))
    owner_sub = str(user_id)

    try:
        await connection.execute(
            "INSERT INTO sessions (id_hash, user_id, expires_at, csrf_secret) "
            "VALUES ($1, $2, NOW() + INTERVAL '1 hour', 'prover-csrf')",
            uuid4().hex + uuid4().hex,
            user_id,
        )
        await connection.execute(
            "INSERT INTO calculations "
            "(calculation_id, operand_a, operator, operand_b, result, owner_sub, owner_name) "
            "VALUES ($1, $2, '+', $3, $4, $5, $6)",
            calculation_id,
            Decimal("10"),
            Decimal("5"),
            Decimal("15"),
            owner_sub,
            owner_name,
        )

        sessions_before = await connection.fetchval(
            "SELECT count(*) FROM sessions WHERE user_id = $1", user_id
        )
        assert sessions_before == 1, "Die Test-Sitzung fehlt vor dem Löschen."

        reader = RecentCalculationsReader(connection)
        history_before = await reader.fetch_history("admin", owner_sub)
        assert any(record.calculation_id == calculation_id for record in history_before), (
            "Die Berechnung fehlt in der Admin-Historie bereits vor dem Löschen."
        )

        await connection.execute("DELETE FROM users WHERE id = $1", user_id)

        users_after = await connection.fetchval("SELECT count(*) FROM users WHERE id = $1", user_id)
        sessions_after = await connection.fetchval(
            "SELECT count(*) FROM sessions WHERE user_id = $1", user_id
        )
        assert users_after == 0, "Die users-Zeile wurde nicht gelöscht."
        assert sessions_after == 0, "Die sessions-Zeile wurde nicht per CASCADE entfernt."

        surviving = await connection.fetch(
            "SELECT owner_sub, calculation_id FROM calculations WHERE calculation_id = $1",
            calculation_id,
        )
        assert len(surviving) == 1, "Die Berechnung wurde mit dem Konto gelöscht."
        assert str(surviving[0]["owner_sub"]) == owner_sub, (
            "owner_sub der überlebenden Berechnung wurde verändert."
        )
        assert str(surviving[0]["calculation_id"]) == str(calculation_id)

        history_after = await reader.fetch_history("admin", owner_sub)
        matching = [record for record in history_after if record.calculation_id == calculation_id]
        assert matching, "Die verwaiste Berechnung fehlt in der Admin-Historie."
        assert matching[0].result == "15"
        assert matching[0].operand_a == "10"
        assert matching[0].operator == "+"
        assert matching[0].operand_b == "5"
    finally:
        await connection.execute(
            "DELETE FROM calculations WHERE calculation_id = $1", calculation_id
        )
        await connection.execute("DELETE FROM users WHERE id = $1", user_id)
