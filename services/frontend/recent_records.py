#!/usr/bin/env python3
# Linting: ruff check services/frontend/recent_records.py
# Testing: pytest tests/unit/test_frontend_api.py tests/unit/test_history_read_rules.py
# Frameworks: ruff, pytest
"""Lesender Zugriff auf Berechnungen aus PostgreSQL."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable
from uuid import UUID

import asyncpg  # pyright: ignore[reportMissingTypeStubs]

from services.shared.decimal_math import format_decimal_fixed, format_utc_timestamp
from services.shared.models import CalculationRecord
from services.shared.otel import sql_with_traceparent

_QUERY = """
SELECT calculation_id, operand_a, operator, operand_b, result, created_at
FROM calculations
ORDER BY created_at DESC, id DESC
LIMIT 10
"""

_HISTORY_USER_QUERY = """
SELECT calculation_id, operand_a, operator, operand_b, result, created_at
FROM calculations
WHERE COALESCE(owner_sub, 'admin') = $1
ORDER BY created_at DESC, id DESC
LIMIT 10
"""

_HISTORY_ADMIN_QUERY = """
WITH ranked AS (
    SELECT
        calculation_id,
        operand_a,
        operator,
        operand_b,
        result,
        created_at,
        ROW_NUMBER() OVER (
            PARTITION BY COALESCE(owner_sub, 'admin')
            ORDER BY created_at DESC, id DESC
        ) AS rn
    FROM calculations
)
SELECT calculation_id, operand_a, operator, operand_b, result, created_at
FROM ranked
WHERE rn <= 10
ORDER BY created_at DESC, id DESC
LIMIT 30
"""

_FETCH_BY_ID_QUERY = """
SELECT
    calculation_id,
    operand_a,
    operator,
    operand_b,
    result,
    created_at,
    COALESCE(owner_sub, 'admin') AS owner_sub,
    status
FROM calculations
WHERE calculation_id = $1
LIMIT 1
"""

_ALLOWED_ADMIN_FOREIGN_STATUSES = {"done", "error"}


@runtime_checkable
class DatabasePool(Protocol):
    """Minimaler asyncpg-Pool für Abfragen und Readiness-Ping."""

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Führt eine Abfrage aus und liefert Zeilen als Mappings."""
        ...

    async def fetchval(self, query: str, *args: object) -> object:
        """Führt eine Abfrage aus und liefert den ersten Wert."""
        ...


@runtime_checkable
class RecentCalculationsReaderProtocol(Protocol):
    """Schnittstelle für die Historien- und DB-Readiness-Abfrage."""

    async def fetch_latest_ten(self) -> list[CalculationRecord]:
        """Liefert die zehn neuesten Berechnungen."""
        ...

    async def fetch_history(self, role: str, owner_sub: str) -> list[CalculationRecord]:
        """Liefert die für Rolle und Eigentümer sichtbare Historie."""
        ...

    async def fetch_by_id(
        self,
        calculation_id: UUID | str,
        role: str,
        owner_sub: str,
    ) -> CalculationRecord | None:
        """Liefert einen sichtbaren Einzeleintrag oder ``None``."""
        ...

    async def ping(self) -> bool:
        """Prüft die Datenbank-Erreichbarkeit."""
        ...


def _format_number(value: object) -> str:
    """Formatiert einen NUMERIC-Wert als Festkomma-String."""
    if isinstance(value, Decimal):
        return format_decimal_fixed(value)
    return str(value)


def _format_timestamp(value: object) -> str:
    """Formatiert einen ``created_at``-Wert bitidentisch zur API-Antwort."""
    if isinstance(value, datetime):
        return format_utc_timestamp(value)
    return str(value)


def _row_to_record(row: Mapping[str, object]) -> CalculationRecord:
    """Wandelt eine Datenbankzeile in einen API-Datensatz um."""
    return CalculationRecord(
        calculation_id=str(row["calculation_id"]),
        operand_a=_format_number(row["operand_a"]),
        operator=str(row["operator"]),
        operand_b=_format_number(row["operand_b"]),
        result=_format_number(row["result"]),
        created_at=_format_timestamp(row["created_at"]),
    )


class RecentCalculationsReader:
    """Liest Berechnungen in absteigender Reihenfolge."""

    def __init__(self, pool: DatabasePool) -> None:
        """Speichert den Datenbank-Pool.

        Args:
            pool: asyncpg-Pool mit ``fetch``/``fetchval``.
        """
        self._pool = pool

    async def fetch_latest_ten(self) -> list[CalculationRecord]:
        """Liefert maximal zehn Datensätze, sortiert nach ``created_at DESC, id DESC``."""
        rows = await self._pool.fetch(sql_with_traceparent(_QUERY))
        return [_row_to_record(row) for row in rows]

    async def fetch_history(self, role: str, owner_sub: str) -> list[CalculationRecord]:
        """Liefert die Historie rollenbasiert pro Eigentümer.

        Args:
            role: ``user`` oder ``admin``.
            owner_sub: Subjektkennung des anfragenden Benutzers.

        Returns:
            Die für die Rolle sichtbaren Datensätze.

        Raises:
            ValueError: Bei unbekannter Rolle.
        """
        if role == "user":
            rows = await self._pool.fetch(sql_with_traceparent(_HISTORY_USER_QUERY), owner_sub)
        elif role == "admin":
            rows = await self._pool.fetch(sql_with_traceparent(_HISTORY_ADMIN_QUERY))
        else:
            raise ValueError(f"Unbekannte Rolle: {role!r}")
        return [_row_to_record(row) for row in rows]

    async def fetch_by_id(
        self,
        calculation_id: UUID | str,
        role: str,
        owner_sub: str,
    ) -> CalculationRecord | None:
        """Lädt einen einzelnen Datensatz unter Berücksichtigung der Leseregeln.

        Args:
            calculation_id: Eindeutige Berechnungs-ID.
            role: ``user`` oder ``admin``.
            owner_sub: Subjektkennung des anfragenden Benutzers.

        Returns:
            Den Datensatz oder ``None``, wenn er nicht existiert oder nicht sichtbar ist.

        Raises:
            ValueError: Bei unbekannter Rolle.
        """
        if role not in {"user", "admin"}:
            raise ValueError(f"Unbekannte Rolle: {role!r}")

        rows = await self._pool.fetch(sql_with_traceparent(_FETCH_BY_ID_QUERY), calculation_id)
        if not rows:
            return None

        row = rows[0]
        row_owner = str(row.get("owner_sub", "admin"))
        status = str(row.get("status", "done"))
        is_owner = row_owner == owner_sub

        if role == "user":
            return _row_to_record(row) if is_owner else None

        # admin: fremde Timeout-Einträge nie sichtbar; eigene immer.
        if is_owner:
            return _row_to_record(row)
        if status in _ALLOWED_ADMIN_FOREIGN_STATUSES:
            return _row_to_record(row)
        return None

    async def ping(self) -> bool:
        """Führt ``SELECT 1`` aus und meldet den DB-Status ohne Exception."""
        try:
            return await self._pool.fetchval("SELECT 1") == 1
        except (asyncpg.PostgresError, OSError):
            return False
