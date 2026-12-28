#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/users.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, asyncpg

"""Nutzer-Repository des Frontend-BFF.

Das Modul definiert den ``UserRecord``, die Normalisierung von Benutzernamen
sowie die Repository-Verträge für lesenden Zugriff und Admin-Verwaltung. Die
produktive ``PostgresUserRepository`` greift auf die Tabelle ``users`` zu.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol, cast

from services.shared.otel import sql_with_traceparent

_SELECT_USERS: str = "SELECT id, username, password_hash, role, disabled FROM users"
_INSERT_USER_SQL: str = (
    "INSERT INTO users (username, password_hash, role) "
    "VALUES ($1, $2, $3) "
    "ON CONFLICT (lower(username)) DO NOTHING "
    "RETURNING id, username, password_hash, role, disabled"
)
_UPDATE_USER_SQL: str = (
    "UPDATE users SET "
    "role = COALESCE($2, role), "
    "disabled = COALESCE($3, disabled), "
    "password_hash = COALESCE($4, password_hash) "
    "WHERE id = $1 "
    "RETURNING id, username, password_hash, role, disabled"
)
_DELETE_USER_SQL: str = "DELETE FROM users WHERE id = $1"


@dataclass(frozen=True)
class UserRecord:
    """Eine ``users``-Zeile des lokalen Benutzer-Stores.

    Attributes:
        user_id: Die stabile Nutzer-ID (``users.id``).
        username: Der normalisierte Login-Name.
        role: Die Rolle (``admin`` oder ``user``).
        password_hash: Der gespeicherte Argon2id-Hash.
        disabled: ``True``, wenn das Konto deaktiviert ist.

    Beispiel:
        >>> UserRecord(1, "admin", "admin", "$argon2id$…", False)
        UserRecord(user_id=1, username='admin', role='admin', password_hash='$argon2id$…', disabled=False)
    """

    user_id: int
    username: str
    role: str
    password_hash: str
    disabled: bool


def normalize_username(username: str) -> str:
    """Normalisiert einen Benutzernamen (strip + casefold).

    Args:
        username: Der rohe Benutzername.

    Returns:
        Den normalisierten Benutzernamen.
    """
    return username.strip().casefold()


def _record_from(row: Mapping[str, object]) -> UserRecord:
    """Baut einen ``UserRecord`` aus einer Datenbankzeile.

    Args:
        row: Die Zeile mit den Spalten ``id``, ``username``, ``password_hash``,
            ``role`` und ``disabled``.

    Returns:
        Den abgebildeten ``UserRecord``.
    """
    return UserRecord(
        user_id=cast("int", row["id"]),
        username=cast("str", row["username"]),
        role=cast("str", row["role"]),
        password_hash=cast("str", row["password_hash"]),
        disabled=cast("bool", row["disabled"]),
    )


class DatabaseConnection(Protocol):
    """Struktureller Vertrag für eine ``asyncpg``-Verbindung."""

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Führt eine Abfrage aus und liefert eine Einzelzeile oder ``None``."""
        ...

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Führt eine Abfrage aus und liefert alle Zeilen."""
        ...

    async def fetchval(self, query: str, *args: object) -> object:
        """Führt eine Abfrage aus und liefert den ersten Wert der ersten Zeile."""
        ...

    async def execute(self, query: str, *args: object) -> object:
        """Führt eine SQL-Anweisung aus."""
        ...


class DatabasePool(Protocol):
    """Struktureller Vertrag für einen ``asyncpg``-Connection-Pool."""

    def acquire(self) -> AbstractAsyncContextManager[object]:
        """Entleiht eine Verbindung aus dem Pool.

        Returns:
            Einen asynchronen Kontextmanager, der die Verbindung beim Verlassen
            an den Pool zurückgibt.
        """
        ...


class UserRepositoryProtocol(Protocol):
    """Vertrag für den lesenden Zugriff auf ``users``."""

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert einen Nutzer anhand des normalisierten Namens.

        Args:
            username: Der normalisierte Benutzername.

        Returns:
            Den ``UserRecord`` oder ``None``, wenn kein Nutzer existiert.
        """
        ...

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert einen Nutzer anhand seiner ID.

        Args:
            user_id: Die Nutzer-ID (``users.id``).

        Returns:
            Den ``UserRecord`` oder ``None``, wenn kein Nutzer existiert.
        """
        ...


class AdminUserRepositoryProtocol(Protocol):
    """Vertrag für die Admin-Verwaltung von ``users``."""

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Legt einen Nutzer an.

        Args:
            username: Der normalisierte Benutzername.
            password_hash: Der vorab erzeugte Argon2id-Hash.
            role: Die Rolle (``admin`` oder ``user``).

        Returns:
            Den angelegten ``UserRecord`` oder ``None`` bei Namenskonflikt.
        """
        ...

    async def list_all(self) -> list[UserRecord]:
        """Liefert alle Nutzer.

        Returns:
            Die Liste aller ``UserRecord``-Instanzen.
        """
        ...

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Ändert Rolle, Status und/oder Passwort eines Nutzers.

        Args:
            user_id: Die Nutzer-ID.
            role: Neue Rolle oder ``None``, wenn unverändert.
            disabled: Neuer Status oder ``None``, wenn unverändert.
            password_hash: Neuer Argon2id-Hash oder ``None``, wenn unverändert.
            conn: Optionale Wiederverwendung einer Verbindung.

        Returns:
            Den geänderten ``UserRecord`` oder ``None`` bei unbekannter ID.
        """
        ...

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """Löscht einen Nutzer.

        Args:
            user_id: Die Nutzer-ID.
            conn: Optionale Wiederverwendung einer Verbindung.

        Returns:
            ``True`` bei Erfolg, ``False`` bei unbekannter ID.
        """
        ...


class PostgresUserRepository:
    """``asyncpg``-Implementierung beider Repository-Verträge."""

    def __init__(self, pool: DatabasePool) -> None:
        """Initialisiert das Repository mit dem Connection-Pool.

        Args:
            pool: Der ``asyncpg``-Connection-Pool.
        """
        self._pool = pool

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert einen Nutzer case-insensitiv über ``lower(username)``.

        Args:
            username: Der (rohe) Benutzername.

        Returns:
            Den ``UserRecord`` oder ``None`` bei unbekanntem Namen.
        """
        normalized = normalize_username(username)
        sql = sql_with_traceparent(f"{_SELECT_USERS} WHERE lower(username) = $1")
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            row = await conn.fetchrow(sql, normalized)
        return _record_from(row) if row is not None else None

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert einen Nutzer anhand seiner ID.

        Args:
            user_id: Die Nutzer-ID (``users.id``).

        Returns:
            Den ``UserRecord`` oder ``None`` bei unbekannter ID.
        """
        sql = sql_with_traceparent(f"{_SELECT_USERS} WHERE id = $1")
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            row = await conn.fetchrow(sql, user_id)
        return _record_from(row) if row is not None else None

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Legt einen Nutzer an; bei Namenskonflikt wird ``None`` geliefert.

        Args:
            username: Der (rohe) Benutzername.
            password_hash: Der vorab erzeugte Argon2id-Hash.
            role: Die Rolle (``admin`` oder ``user``).

        Returns:
            Den angelegten ``UserRecord`` oder ``None`` bei Namenskonflikt.
        """
        normalized = normalize_username(username)
        sql = sql_with_traceparent(_INSERT_USER_SQL)
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            row = await conn.fetchrow(sql, normalized, password_hash, role)
        return _record_from(row) if row is not None else None

    async def list_all(self) -> list[UserRecord]:
        """Liefert alle Nutzer nach ID sortiert.

        Returns:
            Die Liste aller ``UserRecord``-Instanzen.
        """
        sql = sql_with_traceparent(f"{_SELECT_USERS} ORDER BY id")
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            rows = await conn.fetch(sql)
        return [_record_from(row) for row in rows]

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Ändert gesetzte Felder über ``COALESCE`` und liefert den Record.

        Args:
            user_id: Die Nutzer-ID.
            role: Neue Rolle oder ``None``, wenn unverändert.
            disabled: Neuer Status oder ``None``, wenn unverändert.
            password_hash: Neuer Argon2id-Hash oder ``None``, wenn unverändert.
            conn: Optionale Wiederverwendung einer Verbindung.

        Returns:
            Den geänderten ``UserRecord`` oder ``None`` bei unbekannter ID.
        """
        sql = sql_with_traceparent(_UPDATE_USER_SQL)
        args = (user_id, role, disabled, password_hash)
        row = await self._run(conn, sql, args)
        return _record_from(row) if row is not None else None

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """Löscht einen Nutzer und meldet den Erfolg über den Status.

        Args:
            user_id: Die Nutzer-ID.
            conn: Optionale Wiederverwendung einer Verbindung.

        Returns:
            ``True`` bei Erfolg, ``False`` bei unbekannter ID.
        """
        sql = sql_with_traceparent(_DELETE_USER_SQL)
        status = await self._execute(conn, sql, (user_id,))
        return str(status) == "DELETE 1"

    async def _run(
        self, conn: object | None, sql: str, args: tuple[object, ...]
    ) -> Mapping[str, object] | None:
        """Führt eine Einzelzeilen-Abfrage aus (mit oder ohne geliehene Verbindung).

        Args:
            conn: Optionale Wiederverwendung einer Verbindung.
            sql: Die auszuführende Abfrage.
            args: Die gebundenen Parameter.

        Returns:
            Die Einzelzeile oder ``None``.
        """
        if conn is not None:
            verbindung = cast("DatabaseConnection", conn)
            return await verbindung.fetchrow(sql, *args)
        async with self._pool.acquire() as connection:
            verbindung = cast("DatabaseConnection", connection)
            return await verbindung.fetchrow(sql, *args)

    async def _execute(self, conn: object | None, sql: str, args: tuple[object, ...]) -> object:
        """Führt eine SQL-Anweisung aus (mit oder ohne geliehene Verbindung).

        Args:
            conn: Optionale Wiederverwendung einer Verbindung.
            sql: Die auszuführende Anweisung.
            args: Die gebundenen Parameter.

        Returns:
            Den Status der Ausführung.
        """
        if conn is not None:
            verbindung = cast("DatabaseConnection", conn)
            return await verbindung.execute(sql, *args)
        async with self._pool.acquire() as connection:
            verbindung = cast("DatabaseConnection", connection)
            return await verbindung.execute(sql, *args)
