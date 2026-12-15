#!/usr/bin/env python3
# Linting: ruff check services/backend/repository.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""PostgreSQL-Repository für persistierte Berechnungen."""

# pyright: reportMissingTypeStubs=false

from datetime import datetime
from decimal import Decimal
from typing import Protocol

import asyncpg

from services.shared.models import SubmitCalculationCommand
from services.shared.otel import sql_with_traceparent

_INSERT_CALCULATION_SQL = """
INSERT INTO calculations (
    calculation_id, operand_a, operator, operand_b, result, owner_sub, owner_name
)
VALUES ($1, $2, $3, $4, $5, $6, $7)
RETURNING created_at
"""


class CalculationRepositoryProtocol(Protocol):
    """Schnittstelle für das Persistieren eines Berechnungsauftrags."""

    async def insert_calculation(
        self,
        cmd: SubmitCalculationCommand,
        result: Decimal,
    ) -> datetime:
        """Schreibt den Datensatz und liefert den von PostgreSQL erzeugten Zeitstempel."""
        ...


class CalculationRepository:
    """asyncpg-basiertes Repository mit DB-Zeitstempel als einziger Zeitquelle."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        """Speichert den Verbindungspool.

        Args:
            pool: Initialisierter asyncpg-Pool.
        """
        self._pool = pool

    async def insert_calculation(
        self,
        cmd: SubmitCalculationCommand,
        result: Decimal,
    ) -> datetime:
        """Persistiert eine Berechnung und liefert ``created_at`` aus der Datenbank.

        Args:
            cmd: Validierter Berechnungsauftrag.
            result: Exakt berechnetes Ergebnis als ``Decimal``.

        Returns:
            Der von PostgreSQL erzeugte ``TIMESTAMPTZ``-Wert.

        Raises:
            RuntimeError: Wenn die Datenbank keinen gültigen Zeitstempel liefert.
            asyncpg.PostgresError: Bei Datenbankfehlern, die der Worker behandelt.
        """
        created_at = await self._pool.fetchval(  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            sql_with_traceparent(_INSERT_CALCULATION_SQL),
            cmd.calculation_id,
            cmd.operand_a,
            cmd.operator,
            cmd.operand_b,
            result,
            cmd.owner_sub,
            cmd.owner_name,
        )
        if not isinstance(created_at, datetime):
            raise RuntimeError("Die Datenbank lieferte keinen gültigen created_at-Zeitstempel.")
        return created_at
