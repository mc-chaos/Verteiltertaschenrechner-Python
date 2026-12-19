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

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from services.shared.otel import sql_with_traceparent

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

_INSERT_USER = """
INSERT INTO users (username, password_hash, role)
VALUES ($1, $2, $3)
ON CONFLICT (lower(username)) DO NOTHING
RETURNING id AS user_id, username, role, password_hash, disabled
"""

_SELECT_ALL = """
SELECT id AS user_id, username, role, password_hash, disabled
FROM users
ORDER BY id
"""

_UPDATE_USER = """
UPDATE users
SET role = COALESCE($1, role),
    disabled = COALESCE($2, disabled),
    password_hash = COALESCE($3, password_hash)
WHERE id = $4
RETURNING id AS user_id, username, role, password_hash, disabled
"""

_DELETE_USER = """
DELETE FROM users
WHERE id = $1
RETURNING id AS user_id, username, role, password_hash, disabled
"""


class UserPool(Protocol):
    """Minimaler asyncpg-Pool für das Nutzer-Repository."""

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Führt eine Abfrage aus und liefert höchstens eine Zeile."""
        ...

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Führt eine Abfrage aus und liefert alle Zeilen."""
        ...


class UserWriteConnection(Protocol):
    """Minimaler asyncpg-Verbindungsvertrag für transaktionale Schreibzugriffe."""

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


class UserCreatorProtocol(Protocol):
    """Schreibender Zugriff für den idempotenten Startnutzer-Seed."""

    async def create(
        self,
        username: str,
        password_hash: str,
        role: str,
    ) -> UserRecord | None:
        """Legt einen Nutzer an oder liefert ``None`` bei vorhandenem Namen."""
        ...


class AdminUserRepositoryProtocol(UserRepositoryProtocol, UserCreatorProtocol, Protocol):
    """Verwaltender Zugriff auf Nutzer für die Admin-Endpunkte."""

    async def list_all(self) -> list[UserRecord]:
        """Liefert alle Nutzer."""
        ...

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: UserWriteConnection | None = None,
    ) -> UserRecord | None:
        """Ändert gesetzte Felder oder liefert ``None`` bei unbekannter ID."""
        ...

    async def delete(
        self,
        user_id: int,
        *,
        conn: UserWriteConnection | None = None,
    ) -> bool:
        """Löscht einen Nutzer und meldet, ob er existierte."""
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
        row = await self._pool.fetchrow(
            sql_with_traceparent(_SELECT_BY_USERNAME), username.strip().lower()
        )
        return _to_record(row)

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Nutzer zum Primärschlüssel.

        Args:
            user_id: Wert der Spalte ``users.id``.

        Returns:
            Der Datensatz oder ``None``, wenn die ID unbekannt ist.
        """
        row = await self._pool.fetchrow(sql_with_traceparent(_SELECT_BY_ID), user_id)
        return _to_record(row)

    async def create(
        self,
        username: str,
        password_hash: str,
        role: str,
    ) -> UserRecord | None:
        """Legt einen Nutzer an, ohne vorhandene Konten zu überschreiben.

        Der Nutzername wird von Leerzeichen befreit und kanonisch
        kleingeschrieben gespeichert. Der Konflikt zielt auf
        ``lower(username)``, damit auch ein vorhandener Name mit anderer
        Schreibweise nicht überschrieben wird. Ein bereits vergebener Name
        führt dank ``ON CONFLICT DO NOTHING`` zu ``None`` statt zu einer
        Ausnahme oder einem Update.

        Args:
            username: Login-Name des neuen Kontos.
            password_hash: Bereits gehashter Argon2id-String.
            role: Rolle des Kontos, etwa ``admin`` oder ``user``.

        Returns:
            Der angelegte Datensatz oder ``None``, wenn der Name existiert.
        """
        row = await self._pool.fetchrow(
            sql_with_traceparent(_INSERT_USER),
            username.strip().lower(),
            password_hash,
            role,
        )
        return _to_record(row)

    async def list_all(self) -> list[UserRecord]:
        """Liefert alle Nutzer als Datensätze.

        Returns:
            Liste aller Zeilen aus ``users``; unerwartete Zeilen werden
            übersprungen.
        """
        records: list[UserRecord] = []
        for row in await self._pool.fetch(sql_with_traceparent(_SELECT_ALL)):
            record = _to_record(row)
            if record is not None:
                records.append(record)
        return records

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: UserWriteConnection | None = None,
    ) -> UserRecord | None:
        """Ändert die gesetzten Felder eines Nutzers.

        Nicht übergebene Felder bleiben dank ``COALESCE`` unverändert.

        Args:
            user_id: Wert der Spalte ``users.id``.
            role: Neue Rolle oder ``None``.
            disabled: Neuer Deaktivierungsstatus oder ``None``.
            password_hash: Neuer Argon2id-Hash oder ``None``.
            conn: Optionale Verbindung einer laufenden Transaktion; ohne
                Angabe wird der Pool verwendet.

        Returns:
            Der aktualisierte Datensatz oder ``None`` bei unbekannter ID.
        """
        row = await (self._pool if conn is None else conn).fetchrow(
            sql_with_traceparent(_UPDATE_USER),
            role,
            disabled,
            password_hash,
            user_id,
        )
        return _to_record(row)

    async def delete(
        self,
        user_id: int,
        *,
        conn: UserWriteConnection | None = None,
    ) -> bool:
        """Löscht einen Nutzer.

        Args:
            user_id: Wert der Spalte ``users.id``.
            conn: Optionale Verbindung einer laufenden Transaktion; ohne
                Angabe wird der Pool verwendet.

        Returns:
            ``True``, wenn eine Zeile entfernt wurde, sonst ``False``.
        """
        row = await (self._pool if conn is None else conn).fetchrow(
            sql_with_traceparent(_DELETE_USER), user_id
        )
        return row is not None
