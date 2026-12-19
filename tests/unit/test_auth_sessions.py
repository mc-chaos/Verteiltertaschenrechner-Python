#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_sessions.py
# Testing: pytest tests/unit/test_auth_sessions.py
# Frameworks: ruff, pytest
"""Unit-Tests für den serverseitigen Session-Store und die CSRF-Prüfung.

Der Fake-Pool zeichnet SQL und Parameter auf; ein echter Datenbankzugriff
findet nicht statt.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from opentelemetry.sdk.trace import TracerProvider

from services.frontend.app import create_frontend_app
from services.frontend.config import FrontendSettings
from tests.unit.support import (
    FakeMqReader,
    FakeOtelGateway,
    FakeRecentReader,
    FakeSessionStore,
    FakeSoapClient,
    FakeUserRepository,
    default_identity,
    issuer,
)

_NOW = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
_ABSOLUTE_LIFETIME = timedelta(hours=12)
_INACTIVITY_TIMEOUT = timedelta(minutes=30)
_TOUCH_INTERVAL = timedelta(minutes=1)
_TRACEPARENT_COMMENT = re.compile(
    r"^/\*traceparent='00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})'\*/ "
)


def _clock() -> datetime:
    """Feste Uhr für deterministische Ablaufprüfungen."""
    return _NOW


def _sessions() -> Any:
    """Importiert das Session-Modul zur Laufzeit; es existiert noch nicht (RED)."""
    from services.frontend.auth import sessions

    return sessions


def _policy() -> Any:
    """Baut die getestete Session-Policy."""
    return _sessions().SessionPolicy(
        absolute_lifetime=_ABSOLUTE_LIFETIME,
        inactivity_timeout=_INACTIVITY_TIMEOUT,
        touch_interval=_TOUCH_INTERVAL,
    )


class FakeSessionPool:
    """asyncpg-ähnlicher Pool-Fake, der SQL und Parameter aufzeichnet."""

    def __init__(self, row: Mapping[str, object] | None = None) -> None:
        """Initialisiert die aufzuzeichnenden Abfragen und die Antwortzeile."""
        self.row = row
        self.queries: list[tuple[str, tuple[object, ...]]] = []

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Zeichnet die Abfrage auf und liefert die vorbereitete Zeile."""
        self.queries.append((query, args))
        return self.row

    async def execute(self, query: str, *args: object) -> str:
        """Zeichnet schreibende Anweisungen auf."""
        self.queries.append((query, args))
        return "OK"

    def by_keyword(self, keyword: str) -> list[tuple[str, tuple[object, ...]]]:
        """Liefert alle aufgezeichneten Abfragen, die das Schlüsselwort enthalten."""
        return [(query, args) for query, args in self.queries if keyword in query.upper()]


class DisabledAwareSessionPool(FakeSessionPool):
    """Fake, der das WHERE auf ``users.disabled`` wie die Datenbank anwendet."""

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Liefert die Zeile nur, wenn die Abfrage einen deaktivierten Nutzer nicht ausschließt."""
        row = await super().fetchrow(query, *args)
        if row is None or row.get("disabled") is not True:
            return row
        where_clause = query.lower().split(" where ", 1)[-1]
        return None if "disabled" in where_clause else row


def _valid_row() -> dict[str, object]:
    """Eine gerade noch gültige Session-Zeile."""
    return {
        "user_id": 7,
        "username": "ada",
        "role": "admin",
        "csrf_secret": "csrf-abc",
        "expires_at": _NOW + timedelta(hours=1),
        "last_seen": _NOW - timedelta(seconds=5),
    }


async def test_create_returns_raw_id_and_csrf_secret_but_stores_only_hash() -> None:
    """``create`` liefert rohe ID und CSRF-Secret; die DB sieht nur den Hash."""
    sessions = _sessions()
    pool = FakeSessionPool()
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    raw_id, csrf_secret = await store.create(user_id=7, role="user")

    assert isinstance(raw_id, str)
    assert len(raw_id) >= 32
    assert isinstance(csrf_secret, str)
    assert len(csrf_secret) >= 16

    inserts = pool.by_keyword("INSERT INTO SESSIONS")
    assert len(inserts) == 1
    query, args = inserts[0]
    assert raw_id not in query
    assert raw_id not in {str(arg) for arg in args}
    assert 7 in args
    assert csrf_secret in args
    assert _NOW + _ABSOLUTE_LIFETIME in args


async def test_get_returns_identity_for_valid_session() -> None:
    """Eine gültige Session liefert die erwartete Identität."""
    sessions = _sessions()
    pool = FakeSessionPool(_valid_row())
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    identity = await store.get("rohe-session-id")

    expected = sessions.SessionIdentity(
        user_id=7, username="ada", role="admin", csrf_secret="csrf-abc"
    )
    assert identity == expected
    assert len(pool.queries) == 1
    select_query, select_args = pool.queries[0]
    assert "sessions" in select_query.lower()
    assert "rohe-session-id" not in {str(arg) for arg in select_args}


async def test_get_query_excludes_disabled_users() -> None:
    """Die Session-Abfrage filtert deaktivierte Nutzer in der WHERE-Klausel."""
    sessions = _sessions()
    pool = FakeSessionPool(_valid_row())
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    await store.get("rohe-session-id")

    select_query, _ = pool.queries[0]
    normalized = " ".join(select_query.split()).lower()
    where_clause = normalized.split(" where ", 1)[-1]
    assert "users" in normalized
    assert "disabled" in where_clause


async def test_get_rejects_disabled_user_but_accepts_active_user() -> None:
    """Eine gültige Session eines deaktivierten Nutzers ist ungültig; aktive bleiben erlaubt."""
    sessions = _sessions()
    disabled_pool = DisabledAwareSessionPool({**_valid_row(), "disabled": True})
    active_pool = DisabledAwareSessionPool({**_valid_row(), "disabled": False})
    disabled_store = sessions.SessionStore(disabled_pool, _policy(), clock=_clock)
    active_store = sessions.SessionStore(active_pool, _policy(), clock=_clock)

    assert await disabled_store.get("rohe-session-id") is None
    assert await active_store.get("rohe-session-id") is not None


async def test_get_returns_none_when_user_no_longer_exists() -> None:
    """Liefert der JOIN keinen Nutzer mehr (gelöscht), ist die Session ungültig."""
    sessions = _sessions()
    pool = FakeSessionPool(None)
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    assert await store.get("rohe-session-id") is None


async def test_get_returns_none_when_absolute_lifetime_is_exceeded() -> None:
    """Jenseits der absoluten Obergrenze ist die Session ungültig."""
    sessions = _sessions()
    row = _valid_row()
    row["expires_at"] = _NOW - timedelta(seconds=1)
    pool = FakeSessionPool(row)
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    assert await store.get("rohe-session-id") is None


async def test_get_returns_none_after_inactivity_timeout() -> None:
    """Jenseits der Inaktivitätsgrenze ist die Session ungültig."""
    sessions = _sessions()
    row = _valid_row()
    row["last_seen"] = _NOW - _INACTIVITY_TIMEOUT - timedelta(seconds=1)
    pool = FakeSessionPool(row)
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    assert await store.get("rohe-session-id") is None


async def test_get_does_not_touch_last_seen_within_interval() -> None:
    """Innerhalb des Auffrisch-Intervalls bleibt ``last_seen`` unverändert."""
    sessions = _sessions()
    pool = FakeSessionPool(_valid_row())
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    await store.get("rohe-session-id")

    assert pool.by_keyword("UPDATE SESSIONS") == []


async def test_get_touches_last_seen_once_when_interval_passed() -> None:
    """Nach Ablauf des Intervalls wird ``last_seen`` genau einmal aktualisiert."""
    sessions = _sessions()
    row = _valid_row()
    row["last_seen"] = _NOW - _TOUCH_INTERVAL - timedelta(seconds=1)
    pool = FakeSessionPool(row)
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    await store.get("rohe-session-id")

    updates = pool.by_keyword("UPDATE SESSIONS")
    assert len(updates) == 1
    assert "ID_HASH" in updates[0][0].upper()


async def test_session_queries_carry_traceparent_of_active_request_span() -> None:
    """Session-SQL nennt den eingehenden Trace per SQLCommenter; ohne Span nicht."""
    sessions = _sessions()
    pool = FakeSessionPool(_valid_row())
    store = sessions.SessionStore(pool, _policy(), clock=_clock)
    provider = TracerProvider()
    tracer = provider.get_tracer("test")
    try:
        with tracer.start_as_current_span("eingehender-request") as span:
            expected_trace_id = format(span.get_span_context().trace_id, "032x")
            await store.create(user_id=7, role="user")
            await store.get("rohe-session-id")
            await store.delete("rohe-session-id")
    finally:
        provider.shutdown()

    assert len(pool.queries) == 3
    for query, _ in pool.queries:
        match = _TRACEPARENT_COMMENT.match(query)
        assert match is not None, query
        assert match.group(1) == expected_trace_id

    await store.delete("ohne-span")
    query_without_span, _ = pool.queries[-1]
    assert not query_without_span.startswith("/*traceparent=")


async def test_delete_removes_session_by_id_hash() -> None:
    """``delete`` löscht über den Hash, nie über die rohe ID."""
    sessions = _sessions()
    pool = FakeSessionPool()
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    await store.delete("rohe-session-id")

    deletes = pool.by_keyword("DELETE FROM SESSIONS")
    assert len(deletes) == 1
    query, args = deletes[0]
    assert "ID_HASH" in query.upper()
    assert "rohe-session-id" not in {str(arg) for arg in args}


async def test_delete_for_user_removes_all_sessions_of_user() -> None:
    """``delete_for_user`` löscht alle Sessions eines Benutzers."""
    sessions = _sessions()
    pool = FakeSessionPool()
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    await store.delete_for_user(42)

    deletes = pool.by_keyword("DELETE FROM SESSIONS")
    assert len(deletes) == 1
    query, args = deletes[0]
    assert "USER_ID" in query.upper()
    assert args == (42,)


def test_validate_csrf_accepts_exact_match() -> None:
    """Nur der exakt passende Header-Wert wird akzeptiert."""
    sessions = _sessions()
    store = sessions.SessionStore(FakeSessionPool(), _policy(), clock=_clock)
    session = sessions.SessionIdentity(
        user_id=1, username="ada", role="user", csrf_secret="csrf-abc"
    )

    assert store.validate_csrf("csrf-abc", session) is True


@pytest.mark.parametrize("header_value", [None, "", "csrf-ab", "csrf-abc ", "falsch"])
def test_validate_csrf_rejects_missing_or_wrong_value(header_value: str | None) -> None:
    """Fehlende, abweichende oder nur ähnliche Werte werden abgelehnt."""
    sessions = _sessions()
    store = sessions.SessionStore(FakeSessionPool(), _policy(), clock=_clock)
    session = sessions.SessionIdentity(
        user_id=1, username="ada", role="user", csrf_secret="csrf-abc"
    )

    assert store.validate_csrf(header_value, session) is False


async def test_purge_expired_deletes_only_expired_sessions() -> None:
    """``purge_expired`` löscht über den Expiry-Filter, nicht pauschal alle Zeilen."""
    sessions = _sessions()
    pool = FakeSessionPool()
    store = sessions.SessionStore(pool, _policy(), clock=_clock)

    await store.purge_expired()

    deletes = pool.by_keyword("DELETE FROM SESSIONS")
    assert len(deletes) == 1
    query, args = deletes[0]
    normalized = " ".join(query.split()).lower()
    assert " where " in normalized
    where_clause = normalized.split(" where ", 1)[1]
    assert "expires_at" in where_clause
    # Stichtag ist "jetzt": als Parameter aus der Uhr oder direkt per now().
    assert args == () or args == (_NOW,)


class _RecordingPurgeSessionStore(FakeSessionStore):
    """Session-Store-Fake, der die Bereinigung aufzeichnet oder scheitern lässt."""

    def __init__(self, error: Exception | None = None) -> None:
        """Initialisiert den Fake mit einer festen Identität und optionalem Fehler."""
        super().__init__(default_identity())
        self.error = error
        self.purge_calls = 0

    async def purge_expired(self) -> None:
        """Zählt den Aufruf und wirft den konfigurierten Fehler."""
        self.purge_calls += 1
        if self.error is not None:
            raise self.error


def _app_with_session_store(store: FakeSessionStore) -> Any:
    """Baut die Frontend-App mit Fakes, damit der Lifespan ohne DB läuft."""
    return create_frontend_app(
        settings=FrontendSettings(
            enable_grpc_relay=False,
            enable_trace_export=False,
            enable_instrumentation=False,
        ),
        soap_client=FakeSoapClient(),
        mq_reader=FakeMqReader(),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=FakeUserRepository(),
        session_store=store,
        token_issuer=issuer(),
    )


async def test_lifespan_purges_expired_sessions_on_startup() -> None:
    """Beim Start ruft der Lifespan die Session-Bereinigung einmal auf."""
    store = _RecordingPurgeSessionStore()
    app = _app_with_session_store(store)

    async with app.router.lifespan_context(app):
        pass

    assert store.purge_calls == 1


async def test_lifespan_swallows_and_logs_purge_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ein Fehler bei der Bereinigung verhindert den Start nicht und wird geloggt."""
    store = _RecordingPurgeSessionStore(error=RuntimeError("db nicht erreichbar"))
    app = _app_with_session_store(store)

    with caplog.at_level(logging.ERROR, logger="calculator.frontend"):
        async with app.router.lifespan_context(app):
            started = True

    assert started
    assert store.purge_calls == 1
    assert any(
        record.levelno >= logging.ERROR and record.name == "calculator.frontend"
        for record in caplog.records
    )
