#!/usr/bin/env python3
# Linting: ruff check services/frontend/recent_records.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Leseregel für die Berechnungshistorie des Frontend-BFF.

Das Modul trennt den Datenbankzugriff (``RecentCalculationsReaderProtocol``)
von der Rollen-Leseregel: ``history`` liefert die neuesten Einträge gemäß
``user``/``admin``-Regel, ``get`` entscheidet den Einzelabruf mit einheitlicher
Sichtbarkeit. ``RecordVisibility`` benennt die drei Sichtbarkeits-Ergebnisse.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final, Protocol, cast
from uuid import UUID

from services.frontend.auth.users import DatabaseConnection, DatabasePool
from services.frontend.schemas import Record
from services.shared.decimal_math import format_decimal_fixed, format_utc_timestamp
from services.shared.otel import sql_with_traceparent


class RecordVisibility(StrEnum):
    """Sichtbarkeit eines Eintrags für den aufrufenden Nutzer.

    Attributes:
        OWNER: Der Aufrufer ist Eigentümer; der Eintrag ist immer sichtbar.
        ADMIN: Der Aufrufer ist Admin (nicht Eigentümer); sichtbar für
            ``done`` und ``error``, nicht für ``timeout``.
        HIDDEN: Der Eintrag ist nicht sichtbar (fremd oder verborgener
            ``timeout``).
    """

    OWNER = "owner"
    ADMIN = "admin"
    HIDDEN = "hidden"


@dataclass(frozen=True)
class StoredCalculation:
    """Eine ``calculations``-Zeile inklusive Eigentümer- und Statusfeld.

    Attributes:
        calculation_id: Die UUID des Eintrags.
        operand_a: Erster Operand als String.
        operator: Der Operator.
        operand_b: Zweiter Operand als String.
        result: Das formatierte Ergebnis.
        created_at: Der UTC-Zeitstempel mit ``Z``.
        owner_sub: Der autoritative Eigentümer (``users.id`` als String).
        status: Der Status ``done``, ``error`` oder ``timeout``.
    """

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str
    result: str
    created_at: str
    owner_sub: str
    status: str


class RecentCalculationsReaderProtocol(Protocol):
    """Vertrag für den lesenden Zugriff auf ``calculations`` (Historie)."""

    async def list_recent_for_owner(self, owner_sub: str, limit: int) -> list[StoredCalculation]:
        """Liefert die neuesten ``limit`` Einträge eines Eigentümers.

        Args:
            owner_sub: Der Eigentümer (``owner_sub``).
            limit: Die Höchstzahl der Einträge (``created_at DESC, id DESC``).

        Returns:
            Die sortierte Liste der ``StoredCalculation``-Instanzen.
        """
        ...

    async def list_recent_union(
        self, limit_per_owner: int, max_total: int
    ) -> list[StoredCalculation]:
        """Liefert die Union der neuesten Einträge je Eigentümer.

        Args:
            limit_per_owner: Höchstzahl je Eigentümer (``10``).
            max_total: Gesamte Höchstzahl der Zeilen (``30``).

        Returns:
            Die nach ``created_at DESC, id DESC`` sortierte Liste.
        """
        ...

    async def fetch_by_id(self, calculation_id: str) -> StoredCalculation | None:
        """Liefert einen Eintrag anhand seiner ``calculation_id``.

        Args:
            calculation_id: Die UUID des Eintrags.

        Returns:
            Den ``StoredCalculation`` oder ``None`` bei unbekannter ID.
        """
        ...


def _public(record: StoredCalculation) -> Record:
    """Bildet eine gespeicherte Zeile auf den öffentlichen Record ab.

    Args:
        record: Die gespeicherte Zeile mit ``owner_sub`` und ``status``.

    Returns:
        Den öffentlichen ``Record`` ohne Eigentümer- und Statusfelder.
    """
    return Record(
        calculation_id=record.calculation_id,
        operand_a=record.operand_a,
        operator=record.operator,
        operand_b=record.operand_b,
        result=record.result,
        created_at=record.created_at,
    )


async def history(
    reader: RecentCalculationsReaderProtocol,
    user_id: int,
    is_admin: bool,
    *,
    limit_per_owner: int = 10,
    max_total: int = 30,
) -> list[Record]:
    """Liefert die Historie gemäß Rollen-Leseregel.

    Ein ``user`` sieht die neuesten ``limit_per_owner`` eigenen Einträge; ein
    ``admin`` die Union der neuesten ``limit_per_owner`` je Eigentümer,
    insgesamt höchstens ``max_total``. Fremde oder verborgene Einträge sind nie
    sichtbar.

    Args:
        reader: Der Datenbank-Leser für ``calculations``.
        user_id: Die Nutzer-ID des Aufrufers.
        is_admin: ``True``, wenn der Aufrufer die Rolle ``admin`` trägt.
        limit_per_owner: Höchstzahl je Eigentümer (``10``).
        max_total: Gesamte Höchstzahl der Zeilen (``30``).

    Returns:
        Die öffentlichen ``Record``-Instanzen.
    """
    if is_admin:
        stored = await reader.list_recent_union(limit_per_owner, max_total)
    else:
        stored = await reader.list_recent_for_owner(str(user_id), limit_per_owner)
    return [_public(record) for record in stored]


async def get(
    reader: RecentCalculationsReaderProtocol,
    result_id: str,
    user_id: int,
    is_admin: bool,
) -> Record | None:
    """Liefert einen Eintrag nach Sichtbarkeitsregel oder ``None``.

    Der Eigentümer liest seinen Eintrag immer; fremde ``done``- und
    ``error``-Einträge sind nur für ``admin`` lesbar, fremde ``timeout``-Einträge
    auch für ``admin`` nicht. Jeder Fehlschlag wird als ``None`` gemeldet, damit
    die API einheitlich ``404`` antworten kann.

    Args:
        reader: Der Datenbank-Leser für ``calculations``.
        result_id: Die UUID des angefragten Eintrags.
        user_id: Die Nutzer-ID des Aufrufers.
        is_admin: ``True``, wenn der Aufrufer die Rolle ``admin`` trägt.

    Returns:
        Den öffentlichen ``Record`` oder ``None`` bei nicht vorhanden, fremd
        oder verborgen.
    """
    stored = await reader.fetch_by_id(result_id)
    if stored is None:
        return None
    if stored.owner_sub == str(user_id):
        return _public(stored)
    if is_admin and stored.status != "timeout":
        return _public(stored)
    return None


_LIST_FOR_OWNER_SQL: Final[str] = (
    "SELECT calculation_id, operand_a, operator, operand_b, result, created_at, owner_sub, status "
    "FROM calculations WHERE owner_sub = $1 ORDER BY created_at DESC, id DESC LIMIT $2"
)
_LIST_UNION_SQL: Final[str] = (
    "SELECT calculation_id, operand_a, operator, operand_b, result, created_at, owner_sub, status "
    "FROM ("
    "SELECT calculation_id, operand_a, operator, operand_b, result, created_at, owner_sub, status, "
    "id, "
    "ROW_NUMBER() OVER (PARTITION BY owner_sub ORDER BY created_at DESC, id DESC) AS row_num "
    "FROM calculations"
    ") AS ranked "
    "WHERE row_num <= $1 ORDER BY created_at DESC, id DESC LIMIT $2"
)
_FETCH_BY_ID_SQL: Final[str] = (
    "SELECT calculation_id, operand_a, operator, operand_b, result, created_at, owner_sub, status "
    "FROM calculations WHERE calculation_id = $1"
)


def _record_from(row: Mapping[str, object]) -> StoredCalculation:
    """Bildet eine ``calculations``-Zeile auf ``StoredCalculation`` ab.

    Args:
        row: Die Zeile mit den Spalten ``calculation_id``, ``operand_a``,
            ``operator``, ``operand_b``, ``result``, ``created_at``,
            ``owner_sub`` und ``status``.

    Returns:
        Die abgebildete ``StoredCalculation`` mit formatierten String-Feldern.
    """
    return StoredCalculation(
        calculation_id=str(cast("UUID", row["calculation_id"])),
        operand_a=format_decimal_fixed(cast("Decimal", row["operand_a"])),
        operator=cast("str", row["operator"]),
        operand_b=format_decimal_fixed(cast("Decimal", row["operand_b"])),
        result=format_decimal_fixed(cast("Decimal", row["result"])),
        created_at=format_utc_timestamp(cast("datetime", row["created_at"])),
        owner_sub=cast("str", row["owner_sub"]),
        status=cast("str", row["status"]),
    )


class PostgresRecentCalculationsReader:
    """``asyncpg``-Implementierung des ``RecentCalculationsReaderProtocol``.

    Liest die Historie über ``pool.acquire()`` und ``connection.fetch``; die
    Spalten werden auf die öffentlichen String-Felder von ``StoredCalculation``
    abgebildet (UUID als String, ``Decimal`` ohne Nachkomma-Nullen,
    ``created_at`` als UTC-ISO mit ``Z``).
    """

    def __init__(self, pool: DatabasePool) -> None:
        """Initialisiert den Leser mit dem Connection-Pool.

        Args:
            pool: Der ``asyncpg``-Connection-Pool.
        """
        self._pool = pool

    async def list_recent_for_owner(self, owner_sub: str, limit: int) -> list[StoredCalculation]:
        """Liefert die neuesten ``limit`` Einträge eines Eigentümers.

        Args:
            owner_sub: Der Eigentümer (``owner_sub``).
            limit: Die Höchstzahl der Einträge.

        Returns:
            Die sortierte Liste der ``StoredCalculation``-Instanzen.
        """
        async with self._pool.acquire() as connection:
            verbindung = cast("DatabaseConnection", connection)
            zeilen = await verbindung.fetch(
                sql_with_traceparent(_LIST_FOR_OWNER_SQL), owner_sub, limit
            )
        return [_record_from(zeile) for zeile in zeilen]

    async def list_recent_union(
        self, limit_per_owner: int, max_total: int
    ) -> list[StoredCalculation]:
        """Liefert die Union der neuesten Einträge je Eigentümer.

        Args:
            limit_per_owner: Höchstzahl je Eigentümer (``10``).
            max_total: Gesamte Höchstzahl der Zeilen (``30``).

        Returns:
            Die nach ``created_at DESC, id DESC`` sortierte Liste.
        """
        async with self._pool.acquire() as connection:
            verbindung = cast("DatabaseConnection", connection)
            zeilen = await verbindung.fetch(
                sql_with_traceparent(_LIST_UNION_SQL), limit_per_owner, max_total
            )
        return [_record_from(zeile) for zeile in zeilen]

    async def fetch_by_id(self, calculation_id: str) -> StoredCalculation | None:
        """Liefert einen Eintrag anhand seiner ``calculation_id``.

        Args:
            calculation_id: Die UUID des Eintrags.

        Returns:
            Den ``StoredCalculation`` oder ``None`` bei unbekannter ID.
        """
        async with self._pool.acquire() as connection:
            verbindung = cast("DatabaseConnection", connection)
            zeilen = await verbindung.fetch(
                sql_with_traceparent(_FETCH_BY_ID_SQL), UUID(calculation_id)
            )
        return _record_from(zeilen[0]) if zeilen else None
