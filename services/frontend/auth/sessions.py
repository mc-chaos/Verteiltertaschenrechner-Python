#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/sessions.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, asyncpg

"""Session-Speicher des Frontend-BFF.

Das Modul legt die Session-Policy (absolute und Inaktivitätsgrenze), die
``SessionIdentity`` und den PostgreSQL-Session-Store fest. In der Datenbank
steht ausschließlich der SHA-256-Hash der Session-ID.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Protocol, cast

from services.frontend.auth.users import DatabaseConnection, DatabasePool
from services.shared.otel import sql_with_traceparent

_INSERT_SESSION_SQL: Final[str] = (
    "INSERT INTO sessions (id_hash, user_id, expires_at, csrf_secret, last_seen) "
    "VALUES ($1, $2, $3, $4, $5)"
)
_SELECT_SESSION_SQL: Final[str] = (
    "SELECT s.user_id, u.username, u.role, s.csrf_secret, s.expires_at, s.last_seen "
    "FROM sessions s "
    "JOIN users u ON u.id = s.user_id "
    "WHERE s.id_hash = $1 AND u.disabled = FALSE"
)
_DELETE_SESSION_SQL: Final[str] = "DELETE FROM sessions WHERE id_hash = $1"
_DELETE_USER_SESSIONS_SQL: Final[str] = "DELETE FROM sessions WHERE user_id = $1"
_PURGE_EXPIRED_SQL: Final[str] = "DELETE FROM sessions WHERE expires_at <= $1"
_TOUCH_SESSION_SQL: Final[str] = "UPDATE sessions SET last_seen = $2 WHERE id_hash = $1"


def _hash_id(raw_id: str) -> str:
    """Bildet den SHA-256-Hash der rohen Session-ID.

    Args:
        raw_id: Die rohe, opake Session-ID.

    Returns:
        Den hexadezimalen SHA-256-Hash.
    """
    return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SessionPolicy:
    """Lebensdauer-Regeln einer Browser-Session.

    Attributes:
        absolute_lifetime: Absolute Obergrenze der Session (Standard 12 h).
        inactivity_timeout: Inaktivitätsgrenze über ``last_seen``
            (Standard 30 min).
        touch_interval: Mindestabstand zwischen zwei ``last_seen``-Aktualisierungen
            (Standard 1 min).

    Beispiel:
        >>> SessionPolicy()
        SessionPolicy(absolute_lifetime=datetime.timedelta(seconds=43200), inactivity_timeout=datetime.timedelta(seconds=1800), touch_interval=datetime.timedelta(seconds=60))
    """

    absolute_lifetime: timedelta = timedelta(hours=12)
    inactivity_timeout: timedelta = timedelta(minutes=30)
    touch_interval: timedelta = timedelta(minutes=1)


@dataclass(frozen=True)
class SessionIdentity:
    """Die aus einer gültigen Session abgeleitete Identität.

    Attributes:
        user_id: Die Nutzer-ID.
        username: Der Anzeigename.
        role: Die Rolle (``admin`` oder ``user``).
        csrf_secret: Das serverseitige CSRF-Secret der Session.

    Beispiel:
        >>> SessionIdentity(1, "admin", "admin", "geheim")
        SessionIdentity(user_id=1, username='admin', role='admin', csrf_secret='geheim')
    """

    user_id: int
    username: str
    role: str
    csrf_secret: str


class SessionStoreProtocol(Protocol):
    """Vertrag für den PostgreSQL-Session-Store."""

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Legt eine Session an und liefert ``(rohe_id, csrf_secret)``.

        Args:
            user_id: Die Nutzer-ID.
            role: Die Rolle zum Anlagezeitpunkt.

        Returns:
            Ein Tupel aus roher Session-ID und CSRF-Secret.
        """
        ...

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Löst eine rohe Session-ID zur Identität auf.

        Args:
            raw_id: Die rohe, opake Session-ID aus dem Cookie.

        Returns:
            Die ``SessionIdentity`` oder ``None`` bei abgelaufener/ungültiger
            Session.
        """
        ...

    async def delete(self, raw_id: str) -> None:
        """Löscht die Session zur rohen ID.

        Args:
            raw_id: Die rohe Session-ID.
        """
        ...

    async def delete_for_user(self, user_id: int, *, conn: object | None = None) -> None:
        """Löscht alle Sessions eines Nutzers.

        Args:
            user_id: Die Nutzer-ID.
            conn: Optionale Wiederverwendung einer Verbindung.
        """
        ...

    async def purge_expired(self) -> None:
        """Löscht abgelaufene Sessions (best-effort)."""
        ...

    async def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Prüft das CSRF-Token in konstanter Zeit gegen die Session.

        Args:
            header_value: Der Wert des ``X-CSRF-Token``-Headers.
            session: Die Session mit dem serverseitigen Secret.

        Returns:
            ``True``, wenn der Header zum Secret passt.
        """
        ...


class PostgresSessionStore:
    """``asyncpg``-Implementierung des ``SessionStoreProtocol``."""

    def __init__(
        self,
        pool: DatabasePool,
        policy: SessionPolicy | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Initialisiert den Store mit Pool, Policy und Zeitquelle.

        Args:
            pool: Der ``asyncpg``-Connection-Pool.
            policy: Optional überlagerte ``SessionPolicy``; ohne Angabe gilt die
                Standard-Policy.
            clock: Optionale Zeitquelle für Ablauf- und Inaktivitätsprüfung.
        """
        self._pool = pool
        self._policy = policy or SessionPolicy()
        self._clock = clock

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Legt eine Session an und speichert nur den Hash der rohen ID.

        Args:
            user_id: Die Nutzer-ID.
            role: Die Rolle zum Anlagezeitpunkt.

        Returns:
            Ein Tupel aus roher Session-ID und CSRF-Secret.
        """
        raw_id = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(32)
        id_hash = _hash_id(raw_id)
        now = self._clock()
        expires_at = datetime.fromtimestamp(
            now + self._policy.absolute_lifetime.total_seconds(), UTC
        )
        last_seen = datetime.fromtimestamp(now, UTC)
        sql = sql_with_traceparent(_INSERT_SESSION_SQL)
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            await conn.execute(sql, id_hash, user_id, expires_at, csrf, last_seen)
        return raw_id, csrf

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Löst eine Session-ID auf und prüft Ablauf und Inaktivität.

        Args:
            raw_id: Die rohe, opake Session-ID aus dem Cookie.

        Returns:
            Die ``SessionIdentity`` oder ``None`` bei abgelaufener/ungültiger
            Session.
        """
        id_hash = _hash_id(raw_id)
        now_dt = datetime.fromtimestamp(self._clock(), UTC)
        sql = sql_with_traceparent(_SELECT_SESSION_SQL)
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            row = await conn.fetchrow(sql, id_hash)
            if row is None:
                return None
            expires_at = cast("datetime", row["expires_at"])
            last_seen = cast("datetime", row["last_seen"])
            if expires_at <= now_dt or (now_dt - last_seen) > self._policy.inactivity_timeout:
                await conn.execute(sql_with_traceparent(_DELETE_SESSION_SQL), id_hash)
                return None
            if (now_dt - last_seen) >= self._policy.touch_interval:
                await conn.execute(sql_with_traceparent(_TOUCH_SESSION_SQL), id_hash, now_dt)
            return SessionIdentity(
                user_id=cast("int", row["user_id"]),
                username=cast("str", row["username"]),
                role=cast("str", row["role"]),
                csrf_secret=cast("str", row["csrf_secret"]),
            )

    async def delete(self, raw_id: str) -> None:
        """Löscht die Session über den Hash der rohen ID.

        Args:
            raw_id: Die rohe Session-ID.
        """
        sql = sql_with_traceparent(_DELETE_SESSION_SQL)
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            await conn.execute(sql, _hash_id(raw_id))

    async def delete_for_user(self, user_id: int, *, conn: object | None = None) -> None:
        """Löscht alle Sessions eines Nutzers.

        Args:
            user_id: Die Nutzer-ID.
            conn: Optionale Wiederverwendung einer Verbindung.
        """
        sql = sql_with_traceparent(_DELETE_USER_SESSIONS_SQL)
        if conn is not None:
            await cast("DatabaseConnection", conn).execute(sql, user_id)
            return
        async with self._pool.acquire() as connection:
            verbindung = cast("DatabaseConnection", connection)
            await verbindung.execute(sql, user_id)

    async def purge_expired(self) -> None:
        """Löscht abgelaufene Sessions (best-effort)."""
        now_dt = datetime.fromtimestamp(self._clock(), UTC)
        sql = sql_with_traceparent(_PURGE_EXPIRED_SQL)
        async with self._pool.acquire() as connection:
            conn = cast("DatabaseConnection", connection)
            await conn.execute(sql, now_dt)

    async def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Prüft das CSRF-Token in konstanter Zeit gegen das Secret.

        Args:
            header_value: Der Wert des ``X-CSRF-Token``-Headers.
            session: Die Session mit dem serverseitigen Secret.

        Returns:
            ``True``, wenn der Header zum Secret passt.
        """
        if header_value is None:
            return False
        return hmac.compare_digest(
            header_value.encode("utf-8"), session.csrf_secret.encode("utf-8")
        )
