#!/usr/bin/env python3
# Linting: ruff check services/frontend/recent_records.py
# Testing: pytest tests/unit/test_frontend_api.py
# Frameworks: ruff, pytest
"""Lesender Zugriff auf die letzten Berechnungen aus PostgreSQL."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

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
    """Liest die letzten zehn Berechnungen in absteigender Reihenfolge."""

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

    async def ping(self) -> bool:
        """Führt ``SELECT 1`` aus und meldet den DB-Status ohne Exception."""
        try:
            return await self._pool.fetchval("SELECT 1") == 1
        except (asyncpg.PostgresError, OSError):
            return False
