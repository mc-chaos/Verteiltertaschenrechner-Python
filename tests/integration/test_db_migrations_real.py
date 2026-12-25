#!/usr/bin/env python3
# Linting: ruff check tests/integration/test_db_migrations_real.py
# Testing: pytest tests/integration/test_db_migrations_real.py
# Frameworks: ruff, pytest, asyncpg
"""Integrationstest der Migrationen gegen eine echte Wegwerf-PostgreSQL-Datenbank.

Der Test läuft nur, wenn ``CALC_TEST_DATABASE_URL`` gesetzt ist (ein Warden-Skript
startet dafür später einen Wegwerf-Postgres). Er prüft, dass ``ensure_schema``
die Migrationen anwendet, beim zweiten Lauf idempotent nichts mehr tut und das
erwartete Schema samt UNIQUE-Index auf ``lower(username)`` hinterlässt.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Protocol, cast

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import pytest

from services.shared.migrations import MigrationConnection, ensure_schema

_DATABASE_URL_ENV = "CALC_TEST_DATABASE_URL"

_EXPECTED_TABLES = ("calculations", "users", "sessions", "schema_migrations")


class _DbConnection(MigrationConnection, Protocol):
    """Typisierte Sicht auf eine asyncpg-Verbindung ohne Stubs."""

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Führt eine Abfrage aus und liefert zeilenähnliche Mappings."""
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


async def test_ensure_schema_applies_and_is_idempotent(connection: _DbConnection) -> None:
    """Erster Lauf wendet Migrationen an, der zweite Lauf wendet keine mehr an."""
    first_run = await ensure_schema(connection)

    assert first_run, "Erster Lauf gegen leere Wegwerf-DB muss Migrationen anwenden."

    second_run = await ensure_schema(connection)

    assert second_run == [], f"Zweiter Lauf muss idempotent sein, wandte aber {second_run} an."


async def test_ensure_schema_leaves_expected_schema(connection: _DbConnection) -> None:
    """Nach dem Lauf existieren die Kerntabellen und der UNIQUE-Index auf lower(username)."""
    await ensure_schema(connection)

    rows = await connection.fetch(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
    )
    table_names = {str(row["table_name"]) for row in rows}

    for table in _EXPECTED_TABLES:
        assert table in table_names, f"Tabelle {table!r} fehlt nach den Migrationen."

    index_rows = await connection.fetch("SELECT indexdef FROM pg_indexes WHERE tablename = 'users'")
    index_definitions = [str(row["indexdef"]) for row in index_rows]

    assert any(
        "UNIQUE INDEX" in index_def and "lower(username)" in index_def
        for index_def in index_definitions
    ), f"UNIQUE-Index auf lower(username) fehlt; vorhandene Indizes: {index_definitions}"
