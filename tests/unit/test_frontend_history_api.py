#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_history_api.py
# Testing: pytest tests/unit/test_frontend_history_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für ``GET /api/history`` und das ``DatabasePool``-Protokoll."""

from collections.abc import Mapping, Sequence
from typing import cast
from uuid import uuid4

from services.frontend.recent_records import DatabasePool
from tests.unit.support import (
    DEFAULT_USER_ID,
    FakeRecentReader,
    client,
    make_app,
    record,
)


async def test_get_recent_records_returns_at_most_ten_items() -> None:
    """Der Historien-Endpunkt liefert maximal zehn Einträge in DB-Reihenfolge."""
    records = [
        record(uuid4(), created_at=f"2026-01-{index + 1:02d}T00:00:00+00:00") for index in range(10)
    ]
    recent = FakeRecentReader(records)
    app = make_app(recent=recent)

    async with client(app) as http_client:
        response = await http_client.get("/api/history")

    assert response.status_code == 200
    body = cast(dict[str, list[dict[str, object]]], response.json())
    assert list(body) == ["items"]
    assert body["items"] == [entry.model_dump(mode="json") for entry in records]
    assert len(body["items"]) == 10
    # Seit dem Rollen-Vertrag liest der Endpunkt über fetch_history; der Owner
    # kommt aus der Session (Standard-Identität: admin, user_id 7).
    assert recent.history_calls == [("admin", str(DEFAULT_USER_ID))]


class FakePool:
    """Minimaler asyncpg-Pool-Ersatz für ``fetch`` und ``fetchval``."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        """Speichert die zurückzugebenden Zeilen."""
        self.rows = rows
        self.queries: list[str] = []

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Zeichnet die Abfrage auf und liefert die vorbereiteten Zeilen."""
        del args
        self.queries.append(query)
        return self.rows

    async def fetchval(self, query: str, *args: object) -> object:
        """Zeichnet die Abfrage auf und liefert ``1`` als Ping-Ergebnis."""
        del args
        self.queries.append(query)
        return 1


def test_fake_pool_matches_database_protocol() -> None:
    """Der Test-Fake erfüllt das strukturelle ``DatabasePool``-Protokoll."""
    pool: DatabasePool = FakePool([])
    assert pool is not None
