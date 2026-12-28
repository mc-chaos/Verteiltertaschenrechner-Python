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

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from services.frontend.schemas import Record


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

    Raises:
        NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
    """
    raise NotImplementedError("TASK-61: noch nicht implementiert")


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

    Raises:
        NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
    """
    raise NotImplementedError("TASK-61: noch nicht implementiert")
