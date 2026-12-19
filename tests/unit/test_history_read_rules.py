#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_history_read_rules.py
# Testing: pytest tests/unit/test_history_read_rules.py
# Frameworks: ruff, pytest
"""Unit-Tests für per-User-Leseregeln der Berechnungshistorie.

Die Tests verwenden einen Fake-Pool, der SQL und Parameter aufzeichnet.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID, uuid4

import pytest

from services.frontend.recent_records import RecentCalculationsReader


class RecordingPool:
    """Fake-Pool, der Abfragen/Parameter aufzeichnet und konfigurierte Zeilen liefert."""

    def __init__(self, rows: Sequence[Mapping[str, object]] | None = None) -> None:
        """Speichert optionale Ergebniszeilen."""
        self.rows: list[Mapping[str, object]] = list(rows or [])
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Zeichnet die Abfrage auf und liefert die vorbereiteten Zeilen."""
        self.calls.append((query, args))
        return self.rows

    async def fetchval(self, query: str, *args: object) -> object:
        """Liefert einen einfachen Ping-Wert."""
        self.calls.append((query, args))
        return 1


def _row(
    calculation_id: UUID,
    *,
    owner_sub: str = "user-1",
    owner_name: str = "Alice",
    status: str = "done",
    created_at: datetime | None = None,
) -> dict[str, object]:
    """Erzeugt eine vollständige Datenbankzeile für den Reader."""
    return {
        "calculation_id": calculation_id,
        "operand_a": Decimal("2.50"),
        "operator": "+",
        "operand_b": Decimal("3"),
        "result": Decimal("5.5000000000"),
        "created_at": created_at or datetime(2026, 1, 2, tzinfo=UTC),
        "owner_sub": owner_sub,
        "owner_name": owner_name,
        "status": status,
    }


async def test_fetch_history_user_filters_by_owner_and_limits_ten() -> None:
    """User-Rolle fragt nur eigene Einträge mit owner_sub-Parameter und LIMIT 10 ab."""
    calc_id = uuid4()
    pool = RecordingPool([_row(calc_id, owner_sub="user-1")])
    reader = RecentCalculationsReader(pool)

    records = await cast(Any, reader).fetch_history(role="user", owner_sub="user-1")

    assert len(records) == 1
    assert records[0].calculation_id == calc_id
    assert len(pool.calls) == 1
    query, args = pool.calls[0]
    normalized = " ".join(query.split()).upper()
    assert "LIMIT 10" in normalized
    assert "OWNER_SUB" in normalized
    assert "ROW_NUMBER()" not in normalized
    assert args == ("user-1",)


async def test_fetch_history_admin_uses_window_union_and_limits_thirty() -> None:
    """Admin-Rolle nutzt die Window-Funktion pro Eigentümer und LIMIT 30."""
    pool = RecordingPool([_row(uuid4(), owner_sub="admin")])
    reader = RecentCalculationsReader(pool)

    await cast(Any, reader).fetch_history(role="admin", owner_sub="admin")

    assert len(pool.calls) == 1
    query, args = pool.calls[0]
    normalized = " ".join(query.split()).upper()
    assert "ROW_NUMBER()" in normalized
    assert "PARTITION BY" in normalized
    assert "LIMIT 30" in normalized
    # Admin-Query braucht keinen owner_sub-Filterparameter.
    assert args == ()


async def test_fetch_history_user_query_uses_owner_sub_without_coalesce() -> None:
    """Die User-Abfrage vergleicht owner_sub direkt statt über COALESCE."""
    pool = RecordingPool([_row(uuid4(), owner_sub="user-1")])
    reader = RecentCalculationsReader(pool)

    await cast(Any, reader).fetch_history(role="user", owner_sub="user-1")

    query, _ = pool.calls[0]
    normalized = " ".join(query.split()).upper()
    assert "COALESCE" not in normalized
    assert "WHERE OWNER_SUB = $1" in normalized


async def test_fetch_history_admin_query_partitions_by_owner_sub_without_coalesce() -> None:
    """Die Admin-Abfrage partitioniert direkt nach owner_sub statt über COALESCE."""
    pool = RecordingPool([_row(uuid4(), owner_sub="admin")])
    reader = RecentCalculationsReader(pool)

    await cast(Any, reader).fetch_history(role="admin", owner_sub="admin")

    query, _ = pool.calls[0]
    normalized = " ".join(query.split()).upper()
    assert "COALESCE" not in normalized
    assert "PARTITION BY OWNER_SUB" in normalized


async def test_fetch_history_rejects_unknown_role() -> None:
    """Eine unbekannte Rolle wird abgelehnt."""
    reader = RecentCalculationsReader(RecordingPool([]))

    with pytest.raises(ValueError, match=r"role|Rolle"):
        await cast(Any, reader).fetch_history(role="guest", owner_sub="x")


async def test_fetch_by_id_returns_none_for_foreign_user_record() -> None:
    """Ein fremder Eintrag ist für einen User nicht sichtbar (None -> 404)."""
    calc_id = uuid4()
    pool = RecordingPool([_row(calc_id, owner_sub="other-user")])
    reader = RecentCalculationsReader(pool)

    record = await cast(Any, reader).fetch_by_id(calc_id, role="user", owner_sub="user-1")

    assert record is None


async def test_fetch_by_id_returns_own_record_for_user() -> None:
    """Ein eigener Eintrag wird für den User zurückgegeben."""
    calc_id = uuid4()
    pool = RecordingPool([_row(calc_id, owner_sub="user-1")])
    reader = RecentCalculationsReader(pool)

    record = await cast(Any, reader).fetch_by_id(calc_id, role="user", owner_sub="user-1")

    assert record is not None
    assert record.calculation_id == calc_id


async def test_fetch_by_id_returns_none_for_foreign_timeout_even_for_admin() -> None:
    """Ein fremder Timeout-Eintrag bleibt auch für Admin unsichtbar."""
    calc_id = uuid4()
    pool = RecordingPool([_row(calc_id, owner_sub="user-1", status="timeout")])
    reader = RecentCalculationsReader(pool)

    record = await cast(Any, reader).fetch_by_id(calc_id, role="admin", owner_sub="admin")

    assert record is None


async def test_fetch_by_id_allows_admin_to_read_foreign_done_record() -> None:
    """Admin darf fremde done/error-Einträge lesen (nicht-timeout)."""
    calc_id = uuid4()
    pool = RecordingPool([_row(calc_id, owner_sub="user-1", status="done")])
    reader = RecentCalculationsReader(pool)

    record = await cast(Any, reader).fetch_by_id(calc_id, role="admin", owner_sub="admin")

    assert record is not None
    assert record.calculation_id == calc_id


async def test_fetch_by_id_allows_owner_to_read_own_timeout() -> None:
    """Der Eigentümer darf seinen eigenen Timeout-Eintrag lesen."""
    calc_id = uuid4()
    pool = RecordingPool([_row(calc_id, owner_sub="user-1", status="timeout")])
    reader = RecentCalculationsReader(pool)

    record = await cast(Any, reader).fetch_by_id(calc_id, role="user", owner_sub="user-1")

    assert record is not None
    assert record.calculation_id == calc_id
