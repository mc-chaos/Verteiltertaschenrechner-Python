#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/sessions.py
# Testing: pytest tests/unit/test_auth_sessions.py
# Frameworks: ruff, pytest
"""Serverseitiger Session-Store und CSRF-Prüfung für Browser-Requests.

Die rohe Session-ID verlässt den Server nur als Cookie; in der Datenbank steht
ausschließlich ihr SHA-256-Hash. Absolute Lebensdauer und Inaktivitätsgrenze
werden bei jedem Zugriff serverseitig geprüft.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from services.shared.otel import sql_with_traceparent

_RAW_ID_BYTES = 32
_CSRF_SECRET_BYTES = 32

_SELECT_SESSION = """
SELECT s.user_id, u.username, u.role, s.csrf_secret, s.expires_at, s.last_seen
FROM sessions AS s
JOIN users AS u ON u.id = s.user_id
WHERE s.id_hash = $1 AND NOT u.disabled
"""

_INSERT_SESSION = """
INSERT INTO sessions (id_hash, user_id, expires_at, csrf_secret, last_seen)
VALUES ($1, $2, $3, $4, $5)
"""

_TOUCH_SESSION = "UPDATE sessions SET last_seen = $1 WHERE id_hash = $2"
_DELETE_SESSION = "DELETE FROM sessions WHERE id_hash = $1"
_DELETE_USER_SESSIONS = "DELETE FROM sessions WHERE user_id = $1"
_DELETE_EXPIRED_SESSIONS = "DELETE FROM sessions WHERE expires_at < $1"


def _utc_now() -> datetime:
    """Liefert die aktuelle Zeit in UTC."""
    return datetime.now(UTC)


def _as_utc(value: datetime) -> datetime:
    """Normalisiert einen Zeitstempel auf UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _hash_session_id(raw_id: str) -> str:
    """Hasht die rohe Session-ID für die Speicherung."""
    return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class SessionPolicy:
    """Serverseitige Lebensdauer-Grenzen einer Session."""

    absolute_lifetime: timedelta
    inactivity_timeout: timedelta
    touch_interval: timedelta


@dataclass(frozen=True, slots=True)
class SessionIdentity:
    """Geprüfte Identität einer gültigen Session."""

    user_id: int
    username: str
    role: str
    csrf_secret: str


class SessionStoreProtocol(Protocol):
    """Session-Operationen, die die Browser-API der Frontend-Anwendung benötigt."""

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Erzeugt eine Session und liefert rohe ID sowie CSRF-Secret."""
        ...

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Liefert die Identität einer gültigen Session oder ``None``."""
        ...

    async def delete(self, raw_id: str) -> None:
        """Löscht eine Session anhand ihrer rohen ID."""
        ...

    async def purge_expired(self) -> None:
        """Löscht alle abgelaufenen Sessions."""
        ...

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Prüft den CSRF-Header gegen das Session-Secret."""
        ...


class SessionPool(Protocol):
    """Minimaler asyncpg-Pool für den Session-Store."""

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Führt eine Abfrage aus und liefert höchstens eine Zeile."""
        ...

    async def execute(self, query: str, *args: object) -> object:
        """Führt eine schreibende Anweisung aus."""
        ...


class SessionWriteConnection(Protocol):
    """Minimaler asyncpg-Verbindungsvertrag für transaktionale Schreibzugriffe."""

    async def execute(self, query: str, *args: object) -> object:
        """Führt eine schreibende Anweisung aus."""
        ...


class SessionStore:
    """Verwaltet Sessions in PostgreSQL und prüft CSRF-Tokens."""

    def __init__(
        self,
        pool: SessionPool,
        policy: SessionPolicy,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        """Speichert Pool, Policy und Zeitquelle.

        Args:
            pool: asyncpg-ähnlicher Pool.
            policy: Lebensdauer-Grenzen der Session.
            clock: Zeitquelle für deterministische Ablaufprüfungen.
        """
        self._pool = pool
        self._policy = policy
        self._clock = clock

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Erzeugt eine Session und liefert rohe ID sowie CSRF-Secret.

        Args:
            user_id: Primärschlüssel des Nutzers.
            role: Rolle des Nutzers; Rolle und Name werden nicht in
                ``sessions`` dupliziert, sondern beim Lesen aus ``users``
                gejoint.

        Returns:
            Tupel aus roher Session-ID und CSRF-Secret.
        """
        del role
        raw_id = secrets.token_urlsafe(_RAW_ID_BYTES)
        csrf_secret = secrets.token_urlsafe(_CSRF_SECRET_BYTES)
        now = _as_utc(self._clock())
        expires_at = now + self._policy.absolute_lifetime
        await self._pool.execute(
            sql_with_traceparent(_INSERT_SESSION),
            _hash_session_id(raw_id),
            user_id,
            expires_at,
            csrf_secret,
            now,
        )
        return raw_id, csrf_secret

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Lädt und prüft eine Session; abgelaufene Sessions werden gelöscht.

        Args:
            raw_id: Rohe Session-ID aus dem Cookie.

        Returns:
            Die Identität oder ``None`` bei unbekannter, abgelaufener,
            inaktiver Session oder deaktiviertem Nutzer.
        """
        id_hash = _hash_session_id(raw_id)
        row = await self._pool.fetchrow(sql_with_traceparent(_SELECT_SESSION), id_hash)
        if row is None:
            return None

        now = _as_utc(self._clock())
        expires_at = row.get("expires_at")
        last_seen = row.get("last_seen")
        if not isinstance(expires_at, datetime) or not isinstance(last_seen, datetime):
            return None

        expires = _as_utc(expires_at)
        seen = _as_utc(last_seen)
        if expires <= now or seen + self._policy.inactivity_timeout <= now:
            await self._delete_best_effort(id_hash)
            return None

        if now - seen >= self._policy.touch_interval:
            await self._pool.execute(sql_with_traceparent(_TOUCH_SESSION), now, id_hash)

        user_id = row.get("user_id")
        username = row.get("username")
        role = row.get("role")
        csrf_secret = row.get("csrf_secret")
        if (
            not isinstance(user_id, int)
            or not isinstance(username, str)
            or not isinstance(role, str)
            or not isinstance(csrf_secret, str)
        ):
            return None
        return SessionIdentity(
            user_id=user_id,
            username=username,
            role=role,
            csrf_secret=csrf_secret,
        )

    async def delete(self, raw_id: str) -> None:
        """Löscht eine Session anhand des Hashes der rohen ID."""
        await self._pool.execute(sql_with_traceparent(_DELETE_SESSION), _hash_session_id(raw_id))

    async def delete_for_user(
        self,
        user_id: int,
        *,
        conn: SessionWriteConnection | None = None,
    ) -> None:
        """Löscht alle Sessions eines Nutzers (Logout, Rollenwechsel, Deaktivierung).

        Args:
            user_id: Primärschlüssel des Nutzers.
            conn: Optionale Verbindung einer laufenden Transaktion; ohne
                Angabe wird der Pool verwendet.
        """
        await (self._pool if conn is None else conn).execute(
            sql_with_traceparent(_DELETE_USER_SESSIONS), user_id
        )

    async def purge_expired(self) -> None:
        """Löscht alle Sessions, deren absolute Lebensdauer abgelaufen ist.

        Stichtag ist die aktuelle UTC-Zeit der injizierten Uhr. Der Aufruf
        beim Start ist best effort; Fehler behandelt der Aufrufer.
        """
        await self._pool.execute(
            sql_with_traceparent(_DELETE_EXPIRED_SESSIONS), _as_utc(self._clock())
        )

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Vergleicht den ``X-CSRF-Token``-Header mit dem Session-Secret.

        Args:
            header_value: Wert des Headers oder ``None``, wenn er fehlt.
            session: Geprüfte Session-Identität.

        Returns:
            ``True`` nur bei exakter Übereinstimmung.
        """
        if not header_value:
            return False
        return hmac.compare_digest(header_value, session.csrf_secret)

    async def _delete_best_effort(self, id_hash: str) -> None:
        """Löscht eine abgelaufene Session, ohne Fehler zu propagieren."""
        try:
            await self._pool.execute(sql_with_traceparent(_DELETE_SESSION), id_hash)
        except Exception:
            # Best effort: ein fehlgeschlagenes Aufräumen macht die Session
            # nicht wieder gültig.
            return
