#!/usr/bin/env python3
# Linting: ruff check services/backend/repository.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, asyncpg

"""Persistenz von Berechnungsergebnissen in PostgreSQL.

Der Worker persistiert ein erfolgreiches Ergebnis zuerst in der Tabelle
``calculations`` (``INSERT ... RETURNING created_at``) und veröffentlicht es
erst danach über den MQ-Stream. Das von PostgreSQL gelieferte ``created_at``
ist die einzige Zeitstempel-Quelle.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import datetime
from decimal import Decimal
from typing import Final, Protocol

from services.shared.models import SubmitCalculationCommand
from services.shared.otel import sql_with_traceparent

_INSERT_CALCULATION_SQL: Final[str] = (
    "INSERT INTO calculations "
    "(calculation_id, operand_a, operator, operand_b, result, owner_sub, owner_name) "
    "VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING created_at"
)


class DatabaseConnection(Protocol):
    """Struktureller Vertrag für eine ``asyncpg``-Verbindung."""

    async def fetchval(self, query: str, *args: object) -> object:
        """Führt eine Abfrage aus und liefert den ersten Wert der ersten Zeile.

        Args:
            query: Die auszuführende SQL-Abfrage.
            *args: Optionale gebundene Parameter.

        Returns:
            Den ersten Spaltenwert der ersten Zeile oder ``None``.
        """
        ...


class DatabasePool(Protocol):
    """Struktureller Vertrag für einen ``asyncpg``-Connection-Pool."""

    def acquire(self) -> AbstractAsyncContextManager[DatabaseConnection]:
        """Entleiht eine Verbindung aus dem Pool.

        Returns:
            Einen asynchronen Kontextmanager, der eine ``DatabaseConnection``
            liefert und sie beim Verlassen an den Pool zurückgibt.
        """
        ...


class CalculationRepositoryProtocol(Protocol):
    """Vertrag für das Persistieren von Berechnungsergebnissen."""

    async def insert_calculation(
        self,
        command: SubmitCalculationCommand,
        result: Decimal,
        owner_sub: str,
        owner_name: str,
    ) -> datetime:
        """Persistiert eine erfolgreiche Berechnung und liefert ``created_at``.

        Args:
            command: Der validierte Berechnungsauftrag.
            result: Das berechnete Ergebnis als ``Decimal``.
            owner_sub: Die stabile Identität des Eigentümers.
            owner_name: Der Anzeigename des Eigentümers.

        Returns:
            Den von PostgreSQL gelieferten ``created_at``-Zeitstempel.
        """
        ...


class CalculationRepository:
    """``asyncpg``-Implementierung des ``CalculationRepositoryProtocol``.

    Speichert eine erfolgreiche Berechnung über ``INSERT INTO calculations
    (calculation_id, operand_a, operator, operand_b, result, owner_sub,
    owner_name) VALUES (...) RETURNING created_at`` und ergänzt die Abfrage um
    einen SQLCommenter-``traceparent`` über ``sql_with_traceparent``.

    Attributes:
        pool: Der injizierte ``DatabasePool``.
    """

    def __init__(self, pool: DatabasePool) -> None:
        """Initialisiert das Repository mit dem Connection-Pool.

        Args:
            pool: Der ``asyncpg``-Connection-Pool, über den die Verbindungen
                entliehen werden.

        Beispiel:
            >>> repository = CalculationRepository(pool)
        """
        self._pool = pool

    async def insert_calculation(
        self,
        command: SubmitCalculationCommand,
        result: Decimal,
        owner_sub: str,
        owner_name: str,
    ) -> datetime:
        """Persistiert eine erfolgreiche Berechnung und liefert ``created_at``.

        Args:
            command: Der validierte Berechnungsauftrag.
            result: Das berechnete Ergebnis als ``Decimal``.
            owner_sub: Die stabile Identität des Eigentümers.
            owner_name: Der Anzeigename des Eigentümers.

        Returns:
            Den von PostgreSQL gelieferten ``created_at``-Zeitstempel.

        Raises:
            RuntimeError: Mit der Meldung ``Die Datenbank lieferte keinen
                gültigen created_at-Zeitstempel.``, wenn die Datenbank keinen
                ``datetime``-Wert zurückliefert.

        Beispiel:
            >>> import asyncio
            >>> created_at = asyncio.run(
            ...     repository.insert_calculation(command, Decimal("16.5"), "u1", "Alice")
            ... )
        """
        sql = sql_with_traceparent(_INSERT_CALCULATION_SQL)
        async with self._pool.acquire() as connection:
            created_at = await connection.fetchval(
                sql,
                command.calculation_id,
                command.operand_a,
                command.operator,
                command.operand_b,
                result,
                owner_sub,
                owner_name,
            )
        if not isinstance(created_at, datetime):
            raise RuntimeError("Die Datenbank lieferte keinen gültigen created_at-Zeitstempel.")
        return created_at
