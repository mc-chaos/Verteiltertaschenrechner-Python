#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/users.py
# Testing: pytest tests/unit/test_auth_users.py
# Frameworks: ruff, pytest
"""Nutzer-Repository für den lokalen Authentifizierungs-Store.

Liest Datensätze aus der Tabelle ``users`` ausschließlich über
parametrisierte Abfragen. Der Primärschlüssel heißt in der Datenbank ``id``
und wird per SQL-Alias als ``user_id`` selektiert.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

_SELECT_BY_USERNAME = """
SELECT id AS user_id, username, role, password_hash, disabled
FROM users
WHERE lower(username) = lower($1)
"""

_SELECT_BY_ID = """
SELECT id AS user_id, username, role, password_hash, disabled
FROM users
WHERE id = $1
"""


class UserPool(Protocol):
    """Minimaler asyncpg-Pool für das Nutzer-Repository."""

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Führt eine Abfrage aus und liefert höchstens eine Zeile."""
        ...


@dataclass(frozen=True, slots=True)
class UserRecord:
    """Ein Nutzer-Datensatz aus der Tabelle ``users``."""

    user_id: int
    username: str
    role: str
    password_hash: str
    disabled: bool


class UserRepositoryProtocol(Protocol):
    """Lesender Zugriff auf Nutzer, wie ihn die Browser-API benötigt."""

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert den Nutzer zum Namen oder ``None``."""
        ...

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Nutzer zur ID oder ``None``."""
        ...


def _to_record(row: Mapping[str, object] | None) -> UserRecord | None:
    """Bildet eine Datenbankzeile auf :class:`UserRecord` ab.

    Args:
        row: Zeile aus ``users`` oder ``None``.

    Returns:
        Der Datensatz oder ``None`` bei fehlender oder unerwarteter Zeile.
    """
    if row is None:
        return None
    user_id = row.get("user_id")
    username = row.get("username")
    role = row.get("role")
    password_hash = row.get("password_hash")
    disabled = row.get("disabled")
    if (
        not isinstance(user_id, int)
        or not isinstance(username, str)
        or not isinstance(role, str)
        or not isinstance(password_hash, str)
        or not isinstance(disabled, bool)
    ):
        return None
    return UserRecord(
        user_id=user_id,
        username=username,
        role=role,
        password_hash=password_hash,
        disabled=disabled,
    )


class UserRepository:
    """Liest Nutzer über einen asyncpg-ähnlichen Pool."""

    def __init__(self, pool: UserPool) -> None:
        """Speichert den Datenbank-Pool.

        Args:
            pool: asyncpg-ähnlicher Pool mit ``fetchrow``.
        """
        self._pool = pool

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert den Nutzer zum normalisierten Namen.

        Args:
            username: Login-Name; Leerzeichen werden entfernt und die
                Schreibweise vereinheitlicht.

        Returns:
            Der Datensatz oder ``None``, wenn kein Nutzer existiert.
        """
        row = await self._pool.fetchrow(_SELECT_BY_USERNAME, username.strip().lower())
        return _to_record(row)

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Nutzer zum Primärschlüssel.

        Args:
            user_id: Wert der Spalte ``users.id``.

        Returns:
            Der Datensatz oder ``None``, wenn die ID unbekannt ist.
        """
        row = await self._pool.fetchrow(_SELECT_BY_ID, user_id)
        return _to_record(row)
