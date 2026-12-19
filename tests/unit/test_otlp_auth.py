#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_otlp_auth.py
# Testing: pytest tests/unit/test_otlp_auth.py
# Frameworks: ruff, pytest
"""Unit-Tests für Session, Token-Minting und Rate-Limit des OTLP-Browser-Pfads.

Die Tests injizieren ausschließlich Fakes in ``create_frontend_app``; es gibt
keinen echten Datenbank-, Netzwerk- oder Collector-Zugriff.
"""

from __future__ import annotations

import hmac
import importlib
import logging
from collections.abc import Sequence
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.users import UserRecord
from services.frontend.config import FrontendSettings
from services.frontend.otel_gateway import CollectorStatus, OtlpForwardResult
from tests.unit.support import FakeClock, FakeRateLimiter

_SESSION_COOKIE = "calc_session"
_CSRF_TOKEN = "csrf-secret"
_USER_ID = 7
_USERNAME = "ada"
_ROLE = "admin"
_OTLP_COLLECTOR_AUDIENCE = "otlp-collector"
_ISSUED_TOKEN = "header.payload.otlp-signature"
_FORWARD_STATUS = 202
_OTLP_CASES = [
    ("traces", b'{"resourceSpans":[]}', "application/json"),
    ("metrics", b'{"resourceMetrics":[]}', "application/json"),
    ("logs", b'{"resourceLogs":[]}', "application/x-protobuf"),
]


def _settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und echte Verbindungen."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
    )


def _identity(
    *,
    user_id: int = _USER_ID,
    username: str = _USERNAME,
    role: str = _ROLE,
) -> SessionIdentity:
    """Erzeugt eine geprüfte Session-Identität."""
    return SessionIdentity(user_id=user_id, username=username, role=role, csrf_secret=_CSRF_TOKEN)


def _user(
    *,
    user_id: int = _USER_ID,
    username: str = _USERNAME,
    role: str = _ROLE,
) -> UserRecord:
    """Erzeugt einen aktiven Nutzer für das Repository-Fake."""
    return UserRecord(
        user_id=user_id,
        username=username,
        role=role,
        password_hash="",
        disabled=False,
    )


class FakeOtelGateway:
    """Ersatz für das OTel-Gateway mit aufgezeichneten Bearer-Tokens."""

    def __init__(self, forward_status: int = _FORWARD_STATUS) -> None:
        """Speichert den Weiterleitungsstatus und die Aufrufprotokolle."""
        self.forward_status = forward_status
        self.forward_signals: list[tuple[str, bytes, str]] = []
        self.bearer_tokens: list[str] = []

    async def forward_signal(
        self,
        signal: str,
        body: bytes,
        content_type: str,
        bearer_token: str,
    ) -> OtlpForwardResult:
        """Zeichnet Signal, Payload, Content-Type und Bearer-Token auf."""
        self.forward_signals.append((signal, body, content_type))
        self.bearer_tokens.append(bearer_token)
        return OtlpForwardResult(status_code=self.forward_status)

    async def check_collector_status(self) -> CollectorStatus:
        """Liefert einen gesunden Collector (in diesen Tests nicht benötigt)."""
        return CollectorStatus(healthy=True, accepted_spans=0, failed_spans=0)


class FakeTokenIssuer:
    """Ersatz für den lokalen Token-Aussteller mit Aufrufprotokoll."""

    def __init__(self, token: str = _ISSUED_TOKEN) -> None:
        """Speichert das auszugebende Token."""
        self.token = token
        self.issued: list[dict[str, Any]] = []

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Zeichnet die Token-Parameter auf und liefert das Platzhalter-Token."""
        self.issued.append(
            {
                "subject": subject,
                "name": name,
                "role": role,
                "audience": audience,
                "scope": scope,
            }
        )
        return self.token

    def jwks(self) -> dict[str, Any]:
        """Liefert eine leere JWKS (in diesen Tests nicht benötigt)."""
        return {"keys": []}

    @property
    def ttl_seconds(self) -> int:
        """Liefert die Lebensdauer ausgestellter Tokens in Sekunden."""
        return 60


class FakeSessionStore:
    """Ersatz für den Session-Store für die Session-Abhängigkeit."""

    def __init__(self, identity: SessionIdentity | None = None) -> None:
        """Speichert die Identität, die ``get`` zurückliefert."""
        self.identity = identity
        self.get_calls: list[str] = []

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Zeichnet den Cookie-Wert auf und liefert die vorbereitete Identität."""
        self.get_calls.append(raw_id)
        return self.identity

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Liefert feste Cookie-Werte (in diesen Tests nicht benötigt)."""
        del user_id, role
        return "raw-session", _CSRF_TOKEN

    async def delete(self, raw_id: str) -> None:
        """Löscht nichts (in diesen Tests nicht benötigt)."""
        del raw_id

    async def purge_expired(self) -> None:
        """Bereinigt nichts; in diesen Tests nicht benötigt."""

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Vergleicht den CSRF-Header mit dem Wert der Session."""
        expected = session.csrf_secret
        return header_value is not None and hmac.compare_digest(header_value, expected)


class FakeUserRepository:
    """Ersatz für das Nutzer-Repository mit aufgezeichneten Zugriffen."""

    def __init__(self, records: Sequence[UserRecord] | None = None) -> None:
        """Indiziert die Nutzer nach ID und Name."""
        entries = list(records or [])
        self._by_id = {record.user_id: record for record in entries}
        self._by_name = {record.username: record for record in entries}
        self.id_calls: list[int] = []

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Zeichnet die ID auf und liefert den Nutzer oder ``None``."""
        self.id_calls.append(user_id)
        return self._by_id.get(user_id)

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert den Nutzer zum Namen (hier nicht benötigt)."""
        return self._by_name.get(username)


class _Unset:
    """Sentinel, der ``None`` (bewusst fehlender Dienst) von „nicht gesetzt“ trennt."""


_UNSET = _Unset()


def _make_app(
    *,
    otel: FakeOtelGateway | None = None,
    session_store: FakeSessionStore | None = None,
    user_repository: FakeUserRepository | None = None,
    token_issuer: FakeTokenIssuer | _Unset | None = _UNSET,
    otlp_rate_limiter: FakeRateLimiter | None = None,
    otlp_token_cache: Any = None,
) -> FastAPI:
    """Baut eine App mit ausschließlich injizierten Fakes.

    Limiter und Token-Cache werden nur übergeben, wenn der Test sie
    kontrolliert; sonst entscheidet die Laufzeit-Implementierung.
    """
    issuer = FakeTokenIssuer() if isinstance(token_issuer, _Unset) else token_issuer
    extra: dict[str, Any] = {}
    if otlp_rate_limiter is not None:
        extra["otlp_rate_limiter"] = otlp_rate_limiter
    if otlp_token_cache is not None:
        extra["otlp_token_cache"] = otlp_token_cache
    return create_frontend_app(
        settings=_settings(),
        otel_gateway=otel if otel is not None else FakeOtelGateway(),
        user_repository=(
            user_repository if user_repository is not None else FakeUserRepository([_user()])
        ),
        session_store=(
            session_store if session_store is not None else FakeSessionStore(_identity())
        ),
        token_issuer=issuer,
        **extra,
    )


def _client(app: FastAPI, *, authenticated: bool = True) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client mit optionaler Session und CSRF-Header."""
    transport = httpx.ASGITransport(app=app)
    cookies = {_SESSION_COOKIE: "raw-session"} if authenticated else None
    headers = {"X-CSRF-Token": _CSRF_TOKEN} if authenticated else None
    return httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies=cookies,
        headers=headers,
    )


# ---------------------------------------------------------------------------
# Session-Pflicht und Token-Minting je OTLP-Signal
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("signal", "payload", "content_type"), _OTLP_CASES)
async def test_otlp_without_session_is_unauthorized(
    signal: str,
    payload: bytes,
    content_type: str,
) -> None:
    """Ohne Session-Cookie antwortet jedes OTLP-Signal mit 401 und Challenge."""
    otel = FakeOtelGateway()
    issuer = FakeTokenIssuer()
    app = _make_app(otel=otel, token_issuer=issuer)

    async with _client(app, authenticated=False) as client:
        response = await client.post(
            f"/otel/v1/{signal}",
            content=payload,
            headers={"content-type": content_type},
        )

    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Session"
    assert otel.forward_signals == []
    assert issuer.issued == []


async def test_otlp_with_invalid_session_is_unauthorized() -> None:
    """Ein Cookie ohne gültige Session wird wie eine fehlende Session behandelt."""
    otel = FakeOtelGateway()
    app = _make_app(otel=otel, session_store=FakeSessionStore(identity=None))

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=b'{"resourceSpans":[]}',
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Session"
    assert otel.forward_signals == []


@pytest.mark.parametrize(("signal", "payload", "content_type"), _OTLP_CASES)
async def test_otlp_with_session_mints_bearer_token_and_forwards(
    signal: str,
    payload: bytes,
    content_type: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Mit Session wird ein OTLP-Token gemintet, weitergereicht und nicht verraten."""
    caplog.set_level(logging.DEBUG)
    otel = FakeOtelGateway()
    issuer = FakeTokenIssuer()
    limiter = FakeRateLimiter()
    repository = FakeUserRepository([_user()])
    store = FakeSessionStore(_identity())
    app = _make_app(
        otel=otel,
        token_issuer=issuer,
        otlp_rate_limiter=limiter,
        user_repository=repository,
        session_store=store,
    )

    async with _client(app) as client:
        response = await client.post(
            f"/otel/v1/{signal}",
            content=payload,
            headers={"content-type": content_type},
        )

    assert response.status_code == _FORWARD_STATUS
    # Eine Session-Abfrage pro Minting; kein zusätzliches Nutzer-Laden.
    assert store.get_calls == ["raw-session"]
    assert repository.id_calls == []
    assert otel.forward_signals == [(signal, payload, content_type)]
    assert otel.bearer_tokens == [issuer.token]
    assert issuer.issued == [
        {
            "subject": str(_USER_ID),
            "name": _USERNAME,
            "role": _ROLE,
            "audience": _OTLP_COLLECTOR_AUDIENCE,
            "scope": None,
        }
    ]
    assert limiter.keys == [str(_USER_ID)]
    assert issuer.token not in response.text
    assert all(issuer.token not in value for value in response.headers.values())
    assert issuer.token not in caplog.text


@pytest.mark.parametrize(("signal", "payload", "content_type"), _OTLP_CASES)
async def test_otlp_without_token_issuer_fails_closed(
    signal: str,
    payload: bytes,
    content_type: str,
) -> None:
    """Ohne Token-Aussteller antwortet das Frontend fail-closed mit 503."""
    otel = FakeOtelGateway()
    app = _make_app(otel=otel, token_issuer=None)

    async with _client(app) as client:
        response = await client.post(
            f"/otel/v1/{signal}",
            content=payload,
            headers={"content-type": content_type},
        )

    assert response.status_code == 503
    assert otel.forward_signals == []


@pytest.mark.parametrize(("signal", "payload", "content_type"), _OTLP_CASES)
async def test_otlp_rate_limited_returns_429_without_forwarding(
    signal: str,
    payload: bytes,
    content_type: str,
) -> None:
    """Über dem Minting-Limit antwortet das Frontend mit 429 und Retry-After."""
    otel = FakeOtelGateway()
    issuer = FakeTokenIssuer()
    limiter = FakeRateLimiter(retry_after=7)
    app = _make_app(
        otel=otel,
        token_issuer=issuer,
        otlp_rate_limiter=limiter,
    )

    async with _client(app) as client:
        response = await client.post(
            f"/otel/v1/{signal}",
            content=payload,
            headers={"content-type": content_type},
        )

    assert response.status_code == 429
    retry_after = response.headers.get("retry-after")
    assert retry_after is not None
    assert int(retry_after) == 7
    assert limiter.keys == [str(_USER_ID)]
    assert issuer.issued == []
    assert otel.forward_signals == []


# ---------------------------------------------------------------------------
# MintRateLimiter: festes Fenster mit injizierbarer Uhr
# ---------------------------------------------------------------------------


def _mint_rate_limiter(
    *,
    max_requests: int = 30,
    window_seconds: float = 60.0,
    clock: FakeClock,
) -> Any:
    """Erzeugt den realen Limiter über das noch zu implementierende Modul."""
    from services.frontend.app import MintRateLimiter

    return MintRateLimiter(
        max_requests=max_requests,
        window_seconds=window_seconds,
        clock=clock,
    )


def test_mint_rate_limiter_allows_thirty_and_denies_thirty_first() -> None:
    """30 Anfragen im Fenster sind erlaubt, die 31. wird mit Retry-After verweigert."""
    clock = FakeClock()
    limiter = _mint_rate_limiter(clock=clock)

    allowed = [limiter.allow("7") for _ in range(30)]
    denied = limiter.allow("7")

    assert allowed == [None] * 30
    assert isinstance(denied, int)
    assert 1 <= denied <= 60


def test_mint_rate_limiter_allows_again_after_window() -> None:
    """Nach Ablauf des Fensters ist derselbe Schlüssel wieder erlaubt."""
    clock = FakeClock()
    limiter = _mint_rate_limiter(clock=clock)
    for _ in range(30):
        limiter.allow("7")
    assert limiter.allow("7") is not None

    clock.advance(61.0)

    assert limiter.allow("7") is None


def test_mint_rate_limiter_isolates_keys() -> None:
    """Das Limit gilt pro Schlüssel; ein anderer Nutzer hat sein eigenes Budget."""
    clock = FakeClock()
    limiter = _mint_rate_limiter(clock=clock)
    for _ in range(30):
        limiter.allow("7")

    assert limiter.allow("7") is not None
    assert limiter.allow("8") is None


_TRACKED_KEY_CAP = 4096


def test_mint_rate_limiter_prunes_expired_keys_at_capacity() -> None:
    """Bei voller Schlüsseltabelle räumt der Limiter abgelaufene Fenster ab."""
    clock = FakeClock()
    limiter = _mint_rate_limiter(clock=clock)
    for index in range(_TRACKED_KEY_CAP):
        limiter.allow(f"user-{index}")
    assert len(limiter._windows) == _TRACKED_KEY_CAP

    clock.advance(61.0)
    limiter.allow("late")

    assert len(limiter._windows) <= 2


def test_mint_rate_limiter_keeps_live_keys_when_pruning() -> None:
    """Die Bereinigung entfernt nur abgelaufene, nicht noch gültige Fenster."""
    clock = FakeClock()
    limiter = _mint_rate_limiter(clock=clock)
    for index in range(_TRACKED_KEY_CAP - 1):
        limiter.allow(f"user-{index}")
    clock.advance(30.0)
    limiter.allow("fresh")
    assert len(limiter._windows) == _TRACKED_KEY_CAP

    clock.advance(40.0)
    limiter.allow("late")

    assert "fresh" in limiter._windows
    assert len(limiter._windows) <= 2


# ---------------------------------------------------------------------------
# OTLP-Token-Cache: Wiederverwendung bis kurz vor Ablauf
# ---------------------------------------------------------------------------


def _token_cache(*, clock: FakeClock, refresh_skew_seconds: float = 10.0) -> Any:
    """Erzeugt den Token-Cache über das noch zu implementierende Modul."""
    module = cast(Any, importlib.import_module("services.frontend.app"))
    return module.OtlpTokenCache(clock=clock, refresh_skew_seconds=refresh_skew_seconds)


async def test_otlp_reuses_minted_token_within_ttl() -> None:
    """Ein zweiter Export desselben Nutzers mintet nicht erneut."""
    clock = FakeClock()
    cache = _token_cache(clock=clock)
    otel = FakeOtelGateway()
    issuer = FakeTokenIssuer()
    limiter = FakeRateLimiter()
    app = _make_app(
        otel=otel,
        token_issuer=issuer,
        otlp_rate_limiter=limiter,
        otlp_token_cache=cache,
    )

    async with _client(app) as client:
        first = await client.post(
            "/otel/v1/traces",
            content=b'{"resourceSpans":[]}',
            headers={"content-type": "application/json"},
        )
        # Ein inzwischen gesperrter Limiter darf den Cache-Treffer nicht brechen.
        limiter.retry_after = 7
        second = await client.post(
            "/otel/v1/traces",
            content=b'{"resourceSpans":[]}',
            headers={"content-type": "application/json"},
        )

    assert first.status_code == _FORWARD_STATUS
    assert second.status_code == _FORWARD_STATUS
    assert len(issuer.issued) == 1
    assert limiter.keys == [str(_USER_ID)]
    assert otel.bearer_tokens == [issuer.token, issuer.token]


async def test_otlp_remints_after_token_ttl_elapsed() -> None:
    """Nach Ablauf der TTL (minus Marge) wird ein neues Token gemintet."""
    clock = FakeClock()
    cache = _token_cache(clock=clock)
    issuer = FakeTokenIssuer()
    limiter = FakeRateLimiter()
    app = _make_app(
        token_issuer=issuer,
        otlp_rate_limiter=limiter,
        otlp_token_cache=cache,
    )

    async with _client(app) as client:
        await client.post(
            "/otel/v1/traces",
            content=b'{"resourceSpans":[]}',
            headers={"content-type": "application/json"},
        )
        clock.advance(51.0)
        await client.post(
            "/otel/v1/traces",
            content=b'{"resourceSpans":[]}',
            headers={"content-type": "application/json"},
        )

    assert len(issuer.issued) == 2
    assert limiter.keys == [str(_USER_ID), str(_USER_ID)]


async def test_otlp_rate_limited_response_is_not_cached() -> None:
    """Ein 429 des Limiters bleibt bestehen und füllt keinen Cache-Eintrag."""
    clock = FakeClock()
    cache = _token_cache(clock=clock)
    limiter = FakeRateLimiter(retry_after=7)
    app = _make_app(
        otlp_rate_limiter=limiter,
        otlp_token_cache=cache,
    )

    async with _client(app) as client:
        first = await client.post(
            "/otel/v1/traces",
            content=b'{"resourceSpans":[]}',
            headers={"content-type": "application/json"},
        )
        second = await client.post(
            "/otel/v1/traces",
            content=b'{"resourceSpans":[]}',
            headers={"content-type": "application/json"},
        )

    assert first.status_code == 429
    assert second.status_code == 429
    assert limiter.keys == [str(_USER_ID), str(_USER_ID)]
    assert cache.get(str(_USER_ID)) is None


def test_otlp_token_cache_reuses_until_skew_window() -> None:
    """Bis kurz vor Ablauf (TTL minus Marge) wird dasselbe Token geliefert."""
    clock = FakeClock(1000.0)
    cache = _token_cache(clock=clock, refresh_skew_seconds=10.0)
    cache.put("7", "token-one", ttl_seconds=60.0)

    assert cache.get("7") == "token-one"

    clock.advance(49.0)
    assert cache.get("7") == "token-one"

    clock.advance(2.0)
    assert cache.get("7") is None


def test_otlp_token_cache_isolates_keys() -> None:
    """Der Cache trennt Nutzer; ein Eintrag überschreibt keinen anderen."""
    clock = FakeClock()
    cache = _token_cache(clock=clock)
    cache.put("7", "token-seven", ttl_seconds=60.0)
    cache.put("8", "token-eight", ttl_seconds=60.0)

    assert cache.get("7") == "token-seven"
    assert cache.get("8") == "token-eight"


def test_otlp_token_cache_stays_bounded() -> None:
    """Auch bei mehr Schlüsseln als Kapazität wächst der Cache nicht unbegrenzt."""
    clock = FakeClock()
    cache = _token_cache(clock=clock)
    total = _TRACKED_KEY_CAP + 100
    for index in range(total):
        cache.put(f"user-{index}", f"token-{index}", ttl_seconds=60.0)

    cached = sum(1 for index in range(total) if cache.get(f"user-{index}") is not None)

    assert cached <= _TRACKED_KEY_CAP
