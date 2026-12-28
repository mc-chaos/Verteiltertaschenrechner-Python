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

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Final, Protocol

_TASK_MARKER: Final[str] = "TASK-60: noch nicht implementiert"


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
    raise NotImplementedError(_TASK_MARKER)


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
    """``asyncpg``-Implementierung beider Repository-Verträge (Gerüst)."""

    def __init__(self, pool: DatabasePool) -> None:
        """Initialisiert das Repository mit dem Connection-Pool.

        Args:
            pool: Der ``asyncpg``-Connection-Pool.
        """
        self._pool = pool

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Gerüst: liefert einen Nutzer anhand des Namens (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Gerüst: liefert einen Nutzer anhand der ID (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Gerüst: legt einen Nutzer an (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def list_all(self) -> list[UserRecord]:
        """Gerüst: liefert alle Nutzer (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Gerüst: ändert einen Nutzer (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """Gerüst: löscht einen Nutzer (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)
