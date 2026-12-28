#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/sessions.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, asyncpg

"""Session-Speicher des Frontend-BFF.

Das Modul legt die Session-Policy (absolute und Inaktivitätsgrenze), die
``SessionIdentity`` und den Vertrag des PostgreSQL-Session-Stores fest. In der
Datenbank steht ausschließlich der SHA-256-Hash der Session-ID.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Final, Protocol

from services.frontend.auth.users import DatabasePool

_TASK_MARKER: Final[str] = "TASK-60: noch nicht implementiert"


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
    """``asyncpg``-Implementierung des ``SessionStoreProtocol`` (Gerüst)."""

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
        """Gerüst: legt eine Session an (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Gerüst: löst eine Session-ID auf (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def delete(self, raw_id: str) -> None:
        """Gerüst: löscht eine Session (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def delete_for_user(self, user_id: int, *, conn: object | None = None) -> None:
        """Gerüst: löscht alle Sessions eines Nutzers (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def purge_expired(self) -> None:
        """Gerüst: räumt abgelaufene Sessions auf (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    async def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Gerüst: prüft das CSRF-Token (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)
