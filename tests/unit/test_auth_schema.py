#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_schema.py
# Testing: pytest tests/unit/test_auth_schema.py
# Frameworks: ruff, pytest
"""Unit-Tests für das Schema-Setup von Nutzern und Sessions."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncGenerator, Mapping, Sequence

import pytest

from services.shared.migrations import MIGRATIONS_DIR, apply_migrations


class FakeMigrationConnection:
    """Minimaler asyncpg-Fake für Migrationsläufe ohne echte Datenbank."""

    def __init__(self) -> None:
        """Initialisiert Versionsspeicher und Ausführungsprotokoll."""
        self.versions: set[str] = set()
        self.executed_sql: list[str] = []
        self._in_transaction = False

    async def execute(self, query: str, *args: object) -> str:
        """Zeichnet SQL auf und merkt sich eingetragene Migrationen."""
        self.executed_sql.append(query.strip())
        if query.upper().startswith("INSERT INTO SCHEMA_MIGRATIONS") and args:
            self.versions.add(str(args[0]))
        return "OK"

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Liefert die bereits eingetragenen Migrationen."""
        del query, args
        return [{"version": version} for version in sorted(self.versions)]

    @contextlib.asynccontextmanager
    async def transaction(self) -> AsyncGenerator[None]:
        """Simuliert eine Transaktion ohne echte Semantik."""
        if self._in_transaction:
            yield
            return
        self._in_transaction = True
        try:
            yield
        finally:
            self._in_transaction = False


async def test_ensure_schema_calls_apply_migrations_with_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``ensure_schema`` delegiert an ``apply_migrations`` mit dem übergebenen Pool."""
    from services.shared.migrations import ensure_schema

    recorded: list[object] = []

    async def fake_apply_migrations(conn: object, directory: object = None) -> list[str]:
        recorded.append(conn)
        return ["001_calculations_owner_status", "002_users_and_sessions"]

    monkeypatch.setattr("services.shared.migrations.apply_migrations", fake_apply_migrations)
    pool = FakeMigrationConnection()

    await ensure_schema(pool)

    assert recorded
    assert recorded[0] is pool


async def test_project_migrations_apply_users_and_sessions_after_calculations() -> None:
    """Das reale Migrationsverzeichnis wendet 002 nach 001 an."""
    conn = FakeMigrationConnection()

    applied = await apply_migrations(conn, directory=MIGRATIONS_DIR)

    assert "001_calculations_owner_status" in applied
    assert "002_users_and_sessions" in applied
    assert applied.index("001_calculations_owner_status") < applied.index("002_users_and_sessions")
