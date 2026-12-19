#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_api.py
# Testing: pytest tests/unit/test_frontend_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für den Frontend-Service: REST-API, SOAP-Client, MQ und OTel.

Die Tests injizieren ausschließlich Fakes bzw. ``httpx.MockTransport`` in
``create_frontend_app``. Dadurch laufen sie ohne externen Netzwerkzugriff,
Datenbank, Redis oder OTel-Collector. Der Test des HTTPX-Instrumentors nutzt
einen lokalen Loopback-Sink, weil ``MockTransport`` die Instrumentierung umgeht.
"""

import asyncio
import gzip
import hmac
import socket
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from decimal import Decimal
from functools import cache
from typing import Any, cast
from uuid import UUID, uuid4

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import httpx
import jwt
import pytest
import redis.asyncio as redis_asyncio
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm
from opentelemetry.instrumentation.asyncpg import (  # pyright: ignore[reportMissingTypeStubs]
    AsyncPGInstrumentor,
)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from services.frontend.app import (
    FrontendServices,
    _start_runtime,  # pyright: ignore[reportPrivateUsage]
    create_frontend_app,
)
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import UserRecord
from services.frontend.config import FrontendSettings
from services.frontend.mq_reader import (
    BackendComputationError,
    ResultStreamReader,
    ResultTimeoutError,
)
from services.frontend.otel_gateway import (
    CollectorStatus,
    OtelGateway,
    OtelGatewayUnavailableError,
    OtlpForwardResult,
)
from services.frontend.recent_records import DatabasePool
from services.frontend.soap_client import BackendSoapClient, SoapTransportError
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.models import CalculationRecord, SubmitCalculationCommand
from services.shared.otel import AsyncTcpRelay
from services.shared.soap_protocol import (
    SOAP_ACTION_SUBMIT,
    SoapClientFaultError,
    SoapEnvelopeError,
    build_soap_fault_xml,
    build_submit_response_xml,
)

_MAX_OTEL_BYTES = 262_144
_TEST_TIMEOUT_MS = 1234
_SESSION_COOKIE = "calc_session"
_CSRF_TOKEN = "csrf-secret"
_FRONTEND_ISSUER = "http://frontend:8000"
_DEFAULT_USER_ID = 7
_BEARER_VALUE = "test-bearer-token"


def _record(
    calculation_id: UUID,
    *,
    created_at: str = "2026-01-01T00:00:00+00:00",
    result: str = "50",
) -> CalculationRecord:
    """Erzeugt einen gültigen Persistenzdatensatz für Fakes."""
    return CalculationRecord(
        calculation_id=calculation_id,
        operand_a="12.5",
        operator="*",
        operand_b="4",
        result=result,
        created_at=created_at,
    )


class FakeSoapClient:
    """Ersatz für :class:`BackendSoapClient` mit aufzeichnenden Aufrufen."""

    def __init__(self, error: Exception | None = None) -> None:
        """Speichert den optionalen Fehler, den der Aufruf auslösen soll."""
        self.error = error
        self.commands: list[SubmitCalculationCommand] = []
        self.bearer_tokens: list[str] = []

    async def submit_calculation(
        self,
        cmd: SubmitCalculationCommand,
        bearer_token: str,
    ) -> None:
        """Zeichnet Auftrag und Bearer-Token auf und löst optional den Fehler aus."""
        self.commands.append(cmd)
        self.bearer_tokens.append(bearer_token)
        if self.error is not None:
            raise self.error


class FakeMqReader:
    """Ersatz für :class:`ResultStreamReader` inklusive Readiness-Ping."""

    def __init__(
        self,
        record: CalculationRecord | None = None,
        error: Exception | None = None,
        *,
        ping_ok: bool = True,
    ) -> None:
        """Speichert Ergebnis, Fehler und Ping-Status."""
        self.record = record
        self.error = error
        self.ping_ok = ping_ok
        self.calls: list[tuple[UUID, int]] = []
        self.ping_count = 0

    async def await_result(
        self,
        calculation_id: UUID,
        timeout_ms: int = 5000,
    ) -> CalculationRecord:
        """Zeichnet Abruf auf und liefert Ergebnis oder Fehler."""
        self.calls.append((calculation_id, timeout_ms))
        if self.error is not None:
            raise self.error
        return self.record if self.record is not None else _record(calculation_id)

    async def ping(self) -> bool:
        """Liefert den konfigurierten Redis-Status."""
        self.ping_count += 1
        return self.ping_ok


class FakeRecentReader:
    """Ersatz für :class:`RecentCalculationsReader`."""

    def __init__(
        self,
        records: list[CalculationRecord] | None = None,
        *,
        ping_ok: bool = True,
    ) -> None:
        """Speichert Historie und DB-Ping-Status."""
        self.records = records or []
        self.ping_ok = ping_ok
        self.history_calls: list[tuple[str, str]] = []
        self.by_id_calls: list[tuple[UUID | str, str, str]] = []
        self.ping_count = 0

    async def fetch_history(self, role: str, owner_sub: str) -> list[CalculationRecord]:
        """Zeichnet Rolle und Owner auf und liefert die vorbereitete Historie."""
        self.history_calls.append((role, owner_sub))
        return self.records

    async def fetch_by_id(
        self,
        calculation_id: UUID | str,
        role: str,
        owner_sub: str,
    ) -> CalculationRecord | None:
        """Zeichnet den Einzelabruf auf und liefert keinen Datensatz."""
        self.by_id_calls.append((calculation_id, role, owner_sub))
        return None

    async def ping(self) -> bool:
        """Liefert den konfigurierten DB-Status."""
        self.ping_count += 1
        return self.ping_ok


class FakeOtelGateway:
    """Ersatz für :class:`OtelGateway` mit aufgezeichneten Weiterleitungen."""

    def __init__(
        self,
        status: CollectorStatus | None = None,
        *,
        forward_status: int = 202,
        forward_body: bytes = b"",
        forward_content_encoding: str | None = None,
        forward_error: Exception | None = None,
    ) -> None:
        """Speichert Collector-Status und Weiterleitungsverhalten."""
        self.status = status or CollectorStatus(
            healthy=True,
            accepted_spans=0,
            failed_spans=0,
        )
        self.forward_status = forward_status
        self.forward_body = forward_body
        self.forward_content_encoding = forward_content_encoding
        self.forward_error = forward_error
        self.forward_calls: list[tuple[bytes, str]] = []
        self.forward_signals: list[tuple[str, bytes, str]] = []
        self.bearer_tokens: list[str] = []
        self.status_calls = 0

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
        if signal == "traces":
            self.forward_calls.append((body, content_type))
        if self.forward_error is not None:
            raise self.forward_error
        return OtlpForwardResult(
            status_code=self.forward_status,
            body=self.forward_body,
            content_encoding=self.forward_content_encoding,
        )

    async def check_collector_status(self) -> CollectorStatus:
        """Liefert den vorbereiteten Collector-Status."""
        self.status_calls += 1
        return self.status


def _settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und echte Verbindungen."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        mq_timeout_ms=_TEST_TIMEOUT_MS,
    )


class FakeUserRepository:
    """Ersatz für ``UserRepository`` mit aufgezeichneten Zugriffen."""

    def __init__(self, records: Sequence[UserRecord] | None = None) -> None:
        """Indiziert die Nutzer nach ID."""
        self._by_id = {record.user_id: record for record in records or []}
        self.id_calls: list[int] = []
        self.created: list[tuple[str, str, str]] = []

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Zeichnet die ID auf und liefert den Nutzer oder ``None``."""
        self.id_calls.append(user_id)
        return self._by_id.get(user_id)

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Sucht den Nutzer nach Name (für die Protokoll-Konformität)."""
        return next(
            (record for record in self._by_id.values() if record.username == username),
            None,
        )

    async def create(
        self,
        username: str,
        password_hash: str,
        role: str,
    ) -> UserRecord | None:
        """Legt neue Nutzer an und liefert bei Namenskonflikt ``None``."""
        self.created.append((username, password_hash, role))
        if any(record.username == username for record in self._by_id.values()):
            return None
        record = UserRecord(
            user_id=max(self._by_id, default=0) + 1,
            username=username,
            role=role,
            password_hash=password_hash,
            disabled=False,
        )
        self._by_id[record.user_id] = record
        return record


class FakeSessionStore:
    """Ersatz für ``SessionStore`` für die Session-Abhängigkeit."""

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
        return "raw-session", "csrf-value"

    async def delete(self, raw_id: str) -> None:
        """Löscht nichts (in diesen Tests nicht benötigt)."""
        del raw_id

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Vergleicht den CSRF-Header mit dem Wert der Session."""
        expected = session.csrf_secret
        return header_value is not None and hmac.compare_digest(header_value, expected)


class FakeRateLimiter:
    """Ersatz für den Minting-Limiter mit konfigurierbarer Entscheidung."""

    def __init__(self, retry_after: int | None = None) -> None:
        """Speichert die Limiter-Antwort und initialisiert das Schlüsselprotokoll."""
        self.retry_after = retry_after
        self.keys: list[str] = []

    def allow(self, key: str) -> int | None:
        """Zeichnet den Schlüssel auf und liefert ``None`` oder Retry-After."""
        self.keys.append(key)
        return self.retry_after


@cache
def _token_issuer() -> TokenIssuer:
    """Erzeugt einmalig den echten Test-Aussteller des Frontends."""
    return TokenIssuer(issuer=_FRONTEND_ISSUER, ttl_seconds=60)


@cache
def _default_user() -> UserRecord:
    """Liefert den Standardnutzer für nicht explizit gesetzte Fakes."""
    return UserRecord(
        user_id=_DEFAULT_USER_ID,
        username="ada",
        role="admin",
        password_hash="",
        disabled=False,
    )


@cache
def _default_identity() -> SessionIdentity:
    """Liefert die Standard-Session für nicht explizit gesetzte Fakes."""
    return SessionIdentity(user_id=_DEFAULT_USER_ID, role="admin", csrf_secret="csrf-secret")


def _make_app(
    *,
    soap: FakeSoapClient | BackendSoapClient | None = None,
    mq: FakeMqReader | None = None,
    recent: FakeRecentReader | None = None,
    otel: FakeOtelGateway | None = None,
    user_repository: FakeUserRepository | None = None,
    session_store: FakeSessionStore | None = None,
    token_issuer: TokenIssuer | None = None,
    otlp_rate_limiter: FakeRateLimiter | None = None,
) -> FastAPI:
    """Baut eine App mit ausschließlich injizierten Fakes."""
    extra: dict[str, Any] = {}
    if otlp_rate_limiter is not None:
        extra["otlp_rate_limiter"] = otlp_rate_limiter
    return create_frontend_app(
        settings=_settings(),
        soap_client=soap if soap is not None else FakeSoapClient(),
        mq_reader=mq if mq is not None else FakeMqReader(),
        recent_reader=recent if recent is not None else FakeRecentReader(),
        otel_gateway=otel if otel is not None else FakeOtelGateway(),
        user_repository=(
            user_repository
            if user_repository is not None
            else FakeUserRepository([_default_user()])
        ),
        session_store=(
            session_store if session_store is not None else FakeSessionStore(_default_identity())
        ),
        token_issuer=token_issuer if token_issuer is not None else _token_issuer(),
        **extra,
    )


def _client(app: FastAPI, *, authenticated: bool = True) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client, der standardmäßig Session und CSRF-Token sendet."""
    transport = httpx.ASGITransport(app=app)
    cookies = {_SESSION_COOKIE: "raw-session"} if authenticated else None
    headers = {"X-CSRF-Token": _CSRF_TOKEN} if authenticated else None
    return httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies=cookies,
        headers=headers,
    )


async def _oversized_chunks() -> AsyncIterator[bytes]:
    """Liefert einen übergroßen OTLP-Body als Chunked-Transfer."""
    yield b"a" * 200_000
    yield b"b" * 70_000


class _LifespanPool:
    """Minimaler asyncpg-Pool für den Lifespan-Starttest."""

    def __init__(self) -> None:
        """Initialisiert den Pool im geschlossenen Ausgangszustand."""
        self.closed = False

    async def close(self) -> None:
        """Markiert den Pool als geschlossen."""
        self.closed = True


class _RecordingRelay(AsyncTcpRelay):
    """Ersatz für ``AsyncTcpRelay``, der Listen- und Zielparameter aufzeichnet."""

    def __init__(self) -> None:
        """Initialisiert den Ersatz ohne aufgezeichnete Startparameter."""
        super().__init__()
        self.start_args: tuple[str, int, str, int] | None = None
        self.stopped = False

    async def start(
        self,
        listen_host: str,
        listen_port: int,
        target_host: str,
        target_port: int,
    ) -> None:
        """Zeichnet die Parameter auf, ohne einen Socket zu binden."""
        self.start_args = (listen_host, listen_port, target_host, target_port)

    async def stop(self) -> None:
        """Markiert den Ersatz als gestoppt."""
        self.stopped = True


class _RecordingRedisPoolFactory:
    """Zeichnet die Argumente von ``ConnectionPool.from_url`` auf."""

    def __init__(self) -> None:
        """Sichert die Original-Fabrik für den echten Pool."""
        self.max_connections: int | None = None
        self.decode_responses: bool | None = None
        self._original = (  # pyright: ignore[reportUnknownMemberType]
            redis_asyncio.ConnectionPool.from_url
        )

    def __call__(
        self,
        url: str,
        *,
        max_connections: int | None = None,
        decode_responses: bool = False,
    ) -> redis_asyncio.ConnectionPool:
        """Zeichnet die Pool-Parameter auf und erzeugt einen echten Pool."""
        self.max_connections = max_connections
        self.decode_responses = decode_responses
        return self._original(  # pyright: ignore[reportUnknownMemberType]
            url,
            max_connections=max_connections,
            decode_responses=decode_responses,
        )


async def test_start_runtime_starts_relay_and_configures_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Der Lifespan-Start bindet den Relay, setzt Timeouts und schließt Ressourcen."""
    settings = FrontendSettings(
        enable_grpc_relay=True,
        relay_listen_host="localhost",
        relay_listen_port=0,
        collector_grpc_host="localhost",
        collector_grpc_port=1,
        enable_trace_export=False,
        enable_instrumentation=False,
    )
    pool = _LifespanPool()
    pool_kwargs: dict[str, object] = {}

    async def fake_create_pool(**kwargs: object) -> _LifespanPool:
        pool_kwargs.update(kwargs)
        return pool

    monkeypatch.setattr(asyncpg, "create_pool", fake_create_pool)
    pool_factory = _RecordingRedisPoolFactory()
    monkeypatch.setattr(redis_asyncio.ConnectionPool, "from_url", pool_factory)

    services = FrontendServices()
    closers: list[Callable[[], Awaitable[None]]] = []
    provider = TracerProvider()
    relay: AsyncTcpRelay | None = None
    try:
        relay = await _start_runtime(services, settings, provider, closers)
        assert relay is not None
        assert relay.bound_port > 0

        soap = cast(BackendSoapClient, services.soap_client)
        assert isinstance(soap.http_client.timeout, httpx.Timeout)
        assert soap.http_client.timeout.connect == 1.0
        assert soap.http_client.timeout.read == 2.0
        assert pool_factory.max_connections == 32
        assert pool_factory.decode_responses is True
        assert pool_kwargs["min_size"] == 1
        assert pool_kwargs["max_size"] == 10
        assert pool_kwargs["reset"] is reset_stateless_pg_connection
        assert services.mq_reader is not None
        assert services.recent_reader is not None
        assert services.otel_gateway is not None
    finally:
        if relay is not None:
            await relay.stop()
        for closer in reversed(closers):
            await closer()
        provider.shutdown()

    assert relay is not None
    assert relay.bound_port == 0
    assert pool.closed is True


def test_collector_grpc_port_defaults_to_nginx_otlp_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Der Relay zielt standardmäßig auf 4320; der Listen-Port bleibt 4317."""
    monkeypatch.delenv("OTEL_COLLECTOR_GRPC_PORT", raising=False)

    settings = FrontendSettings()
    from_env = FrontendSettings.from_env()

    assert settings.relay_listen_port == 4317
    assert settings.collector_grpc_host == "otel-collector"
    assert settings.collector_grpc_port == 4320
    assert from_env.collector_grpc_port == 4320


async def test_start_runtime_relays_to_nginx_otlp_port_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Override startet der Relay mit Ziel-Port 4320."""
    settings = FrontendSettings(
        enable_grpc_relay=True,
        relay_listen_host="localhost",
        relay_listen_port=0,
        collector_grpc_host="localhost",
        enable_trace_export=False,
        enable_instrumentation=False,
    )
    relay = _RecordingRelay()
    monkeypatch.setattr("services.frontend.app.AsyncTcpRelay", lambda: relay)
    pool = _LifespanPool()

    async def fake_create_pool(**_kwargs: object) -> _LifespanPool:
        return pool

    monkeypatch.setattr(asyncpg, "create_pool", fake_create_pool)
    monkeypatch.setattr(
        redis_asyncio.ConnectionPool,
        "from_url",
        _RecordingRedisPoolFactory(),
    )

    services = FrontendServices()
    closers: list[Callable[[], Awaitable[None]]] = []
    provider = TracerProvider()
    try:
        started = await _start_runtime(services, settings, provider, closers)
        assert started is relay
        assert relay.start_args is not None
        _, _, target_host, target_port = relay.start_args
        assert target_host == "localhost"
        assert target_port == 4320
    finally:
        await relay.stop()
        for closer in reversed(closers):
            await closer()
        provider.shutdown()

    assert pool.closed is True
    assert relay.stopped is True


# ---------------------------------------------------------------------------
# POST /api/calculate
# ---------------------------------------------------------------------------


async def test_calculate_returns_record_and_calls_services() -> None:
    """Gültige Eingabe erzeugt ID, ruft SOAP und MQ auf und liefert den Datensatz."""
    soap = FakeSoapClient()
    mq = FakeMqReader()
    app = _make_app(soap=soap, mq=mq, recent=FakeRecentReader())

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "12.5", "operator": "*", "operand_b": "4"},
        )

    assert response.status_code == 200
    body = cast(dict[str, object], response.json())
    assert body["operand_a"] == "12.5"
    assert body["operator"] == "*"
    assert body["operand_b"] == "4"
    assert body["result"] == "50"

    assert len(soap.commands) == 1
    command = soap.commands[0]
    assert str(command.calculation_id) == body["calculation_id"]
    assert command.operand_a == Decimal("12.5")
    assert mq.calls == [(command.calculation_id, _TEST_TIMEOUT_MS)]


async def test_calculate_rejects_division_by_zero_without_soap_call() -> None:
    """Division durch Null wird vor jedem SOAP-Aufruf mit 422 abgewiesen."""
    soap = FakeSoapClient()
    app = _make_app(soap=soap)

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "/", "operand_b": "0"},
        )

    assert response.status_code == 422
    assert soap.commands == []


async def test_calculate_rejects_invalid_operator_with_422() -> None:
    """Ein unbekannter Operator wird bereits von Pydantic mit 422 abgewiesen."""
    soap = FakeSoapClient()
    app = _make_app(soap=soap)

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "%", "operand_b": "2"},
        )

    assert response.status_code == 422
    assert soap.commands == []
    body = cast(dict[str, object], response.json())
    assert "detail" in body


async def test_calculate_maps_soap_fault_to_422() -> None:
    """Ein SOAP-Client-Fault des Backends wird auf HTTP 422 abgebildet."""
    soap = FakeSoapClient(error=SoapClientFaultError("soapenv:Client: ungültig"))
    app = _make_app(soap=soap)

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 422
    body = cast(dict[str, object], response.json())
    assert "soapenv:Client" in str(body["detail"])


async def test_calculate_maps_soap_transport_error_to_502() -> None:
    """Ein Verbindungsfehler zum SOAP-Backend wird auf HTTP 502 abgebildet."""
    soap = FakeSoapClient(error=SoapTransportError("Backend nicht erreichbar"))
    app = _make_app(soap=soap)

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502


async def test_calculate_maps_soap_envelope_error_to_502() -> None:
    """Ein SOAP-Server-/Envelope-Fehler wird auf HTTP 502 abgebildet."""
    soap = FakeSoapClient(error=SoapEnvelopeError("SOAP Server-Fehler (soapenv:Server)"))
    app = _make_app(soap=soap)

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502


async def test_calculate_maps_backend_overload_to_503_with_retry_after() -> None:
    """Ein HTTP-503 des Backends wird auf 503 mit dessen Retry-After abgebildet.

    Das Frontend übernimmt den vom Backend gesendeten Wert exakt, statt ihn
    durch einen eigenen festen Wert zu ersetzen.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            content=build_soap_fault_xml("soapenv:Server", "Backend überlastet."),
            headers={"content-type": "text/xml", "retry-after": "7"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = _make_app(soap=soap)

        async with _client(app) as client:
            response = await client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 503
    assert response.headers["retry-after"] == "7"
    assert response.json()["detail"].startswith("Das SOAP-Backend ist überlastet:")


async def test_calculate_falls_back_to_default_retry_after_without_backend_header() -> None:
    """Fehlt am Backend-503 der Retry-After-Header, gilt der Fallback von 5 s."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            content=build_soap_fault_xml("soapenv:Server", "Backend überlastet."),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = _make_app(soap=soap)

        async with _client(app) as client:
            response = await client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.json()["detail"].startswith("Das SOAP-Backend ist überlastet:")


async def test_calculate_maps_backend_computation_error_to_502() -> None:
    """Ein ``status=error``-Payload aus dem Stream wird auf HTTP 502 abgebildet."""
    mq = FakeMqReader(error=BackendComputationError("Berechnung fehlgeschlagen"))
    app = _make_app(mq=mq)

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502


async def test_calculate_maps_result_timeout_to_504() -> None:
    """Ein abgelaufenes XREAD wird auf HTTP 504 abgebildet."""
    mq = FakeMqReader(error=ResultTimeoutError("kein Ergebnis"))
    app = _make_app(mq=mq)

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 504


def _decode_backend_token(token: str) -> dict[str, Any]:
    """Dekodiert ein vom Frontend ausgestelltes Backend-Token."""
    keys = cast(list[dict[str, Any]], _token_issuer().jwks()["keys"])
    public_key: Any = RSAAlgorithm.from_jwk(keys[0])
    return jwt.decode(
        token,
        public_key,
        algorithms=["RS256"],
        audience="backend",
        issuer=_FRONTEND_ISSUER,
    )


async def test_calculate_without_session_is_unauthorized() -> None:
    """Ohne Session-Cookie wird ``/api/calculate`` mit 401 abgewiesen."""
    soap = FakeSoapClient()
    app = _make_app(soap=soap)

    async with _client(app, authenticated=False) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert soap.commands == []


@pytest.mark.parametrize(
    "records",
    [
        [],
        [
            UserRecord(
                user_id=_DEFAULT_USER_ID,
                username="ada",
                role="admin",
                password_hash="",
                disabled=True,
            )
        ],
    ],
    ids=["unknown", "disabled"],
)
async def test_calculate_rejects_missing_or_disabled_user(
    records: list[UserRecord],
) -> None:
    """Ein unbekannter oder deaktivierter Nutzer beendet die Session mit 401."""
    soap = FakeSoapClient()
    app = _make_app(soap=soap, user_repository=FakeUserRepository(records))

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 401
    assert soap.commands == []


async def test_calculate_sends_minted_backend_token_to_soap_client() -> None:
    """Der SOAP-Client erhält ein RS256-Token mit Identität aus Session und Nutzer."""
    soap = FakeSoapClient()
    user = UserRecord(
        user_id=9,
        username="grace",
        role="user",
        password_hash="",
        disabled=False,
    )
    app = _make_app(
        soap=soap,
        user_repository=FakeUserRepository([user]),
        session_store=FakeSessionStore(
            SessionIdentity(user_id=9, role="user", csrf_secret="csrf-secret")
        ),
    )

    async with _client(app) as client:
        response = await client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 200
    assert len(soap.bearer_tokens) == 1
    payload = _decode_backend_token(soap.bearer_tokens[0])
    assert payload["sub"] == "9"
    assert payload["name"] == "grace"
    assert payload["role"] == "user"
    assert payload["typ"] == "at+jwt"


# ---------------------------------------------------------------------------
# GET /auth/jwks
# ---------------------------------------------------------------------------


async def test_jwks_endpoint_serves_public_keys_without_auth() -> None:
    """Die JWKS ist ohne Session erreichbar und enthält nur öffentliche Parameter."""
    app = _make_app()

    async with _client(app, authenticated=False) as client:
        response = await client.get("/auth/jwks")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = cast(dict[str, Any], response.json())
    assert body == _token_issuer().jwks()
    for key in cast(list[dict[str, Any]], body["keys"]):
        assert set(key) == {"kty", "use", "alg", "kid", "n", "e"}


async def test_jwks_without_bound_issuer_is_unavailable() -> None:
    """Ohne gebundenen Aussteller antwortet der Endpunkt fail-closed mit 503."""
    app = create_frontend_app(
        settings=_settings(),
        soap_client=FakeSoapClient(),
        mq_reader=FakeMqReader(),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=FakeUserRepository(),
        session_store=FakeSessionStore(),
        token_issuer=None,
    )

    async with _client(app, authenticated=False) as client:
        response = await client.get("/auth/jwks")

    assert response.status_code == 503


# ---------------------------------------------------------------------------
# GET /api/history
# ---------------------------------------------------------------------------


async def test_get_recent_records_returns_at_most_ten_items() -> None:
    """Der Historien-Endpunkt liefert maximal zehn Einträge in DB-Reihenfolge."""
    records = [
        _record(uuid4(), created_at=f"2026-01-{index + 1:02d}T00:00:00+00:00")
        for index in range(10)
    ]
    recent = FakeRecentReader(records)
    app = _make_app(recent=recent)

    async with _client(app) as client:
        response = await client.get("/api/history")

    assert response.status_code == 200
    body = cast(dict[str, list[dict[str, object]]], response.json())
    assert list(body) == ["items"]
    assert body["items"] == [record.model_dump(mode="json") for record in records]
    assert len(body["items"]) == 10
    # Seit dem Rollen-Vertrag liest der Endpunkt über fetch_history; der Owner
    # kommt aus der Session (Standard-Identität: admin, user_id 7).
    assert recent.history_calls == [("admin", str(_DEFAULT_USER_ID))]


# ---------------------------------------------------------------------------
# POST /otel/v1/traces
# ---------------------------------------------------------------------------


async def test_otel_proxy_rejects_oversized_payload() -> None:
    """Ein Payload über 256 KiB wird mit 413 abgewiesen und nicht weitergeleitet."""
    otel = FakeOtelGateway()
    app = _make_app(otel=otel)

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=b"x" * (_MAX_OTEL_BYTES + 1),
            headers={"content-type": "application/x-protobuf"},
        )

    assert response.status_code == 413
    assert otel.forward_calls == []


async def test_otel_proxy_rejects_oversized_chunked_payload() -> None:
    """Auch ein übergroßer Chunked-Body ohne Content-Length liefert 413."""
    otel = FakeOtelGateway()
    app = _make_app(otel=otel)

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=_oversized_chunks(),
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 413
    assert otel.forward_calls == []


async def test_otel_proxy_forwards_valid_payload() -> None:
    """Ein gültiger OTLP-Payload wird mit Content-Type weitergereicht."""
    otel = FakeOtelGateway(forward_status=202)
    app = _make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())
    payload = b'{"resourceSpans":[]}'

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=payload,
            headers={"content-type": "application/json; charset=utf-8"},
        )

    assert response.status_code == 202
    assert otel.forward_calls == [(payload, "application/json; charset=utf-8")]


async def test_otel_proxy_forwards_upstream_body_and_content_encoding() -> None:
    """Der Collector-Body und sein Content-Encoding erreichen den Client."""
    plain = b"collector-antwort"
    compressed = gzip.compress(plain)
    otel = FakeOtelGateway(
        forward_status=200,
        forward_body=compressed,
        forward_content_encoding="gzip",
    )
    app = _make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=b"{}",
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 200
    assert response.headers["content-encoding"] == "gzip"
    # HTTPX dekodiert den durchgereichten gzip-Body genau einmal.
    assert response.content == plain


async def test_otel_proxy_forwards_upstream_error_status_and_body() -> None:
    """Ein Fehlerstatus des Collectors bleibt samt Body sichtbar."""
    otel = FakeOtelGateway(
        forward_status=503,
        forward_body=b"collector nicht bereit",
    )
    app = _make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=b"{}",
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 503
    assert response.content == b"collector nicht bereit"


async def test_otel_proxy_rejects_unsupported_content_type() -> None:
    """Nicht-OTLP-Content-Types werden mit 415 abgewiesen."""
    otel = FakeOtelGateway()
    app = _make_app(otel=otel)

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=b"payload",
            headers={"content-type": "text/plain"},
        )

    assert response.status_code == 415
    assert otel.forward_calls == []


async def test_otel_proxy_maps_unreachable_collector_to_502() -> None:
    """Ist der Collector nicht erreichbar, antwortet das Gateway mit 502."""
    otel = FakeOtelGateway(forward_error=OtelGatewayUnavailableError("Collector nicht erreichbar"))
    app = _make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/traces",
            content=b"{}",
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 502


async def test_otel_proxy_rejects_non_post_methods() -> None:
    """Andere HTTP-Methoden auf dem OTLP-Pfad liefern 405."""
    app = _make_app()

    async with _client(app) as client:
        response = await client.get("/otel/v1/traces")

    assert response.status_code == 405


async def test_otel_metrics_proxy_forwards_valid_payload() -> None:
    """``/otel/v1/metrics`` reicht den Payload als Metrik-Signal weiter."""
    otel = FakeOtelGateway(forward_status=200)
    app = _make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/metrics",
            content=b'{"resourceMetrics":[]}',
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 200
    assert otel.forward_signals == [("metrics", b'{"resourceMetrics":[]}', "application/json")]


async def test_otel_logs_proxy_forwards_valid_payload() -> None:
    """``/otel/v1/logs`` reicht den Payload als Log-Signal weiter."""
    otel = FakeOtelGateway(forward_status=202)
    app = _make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with _client(app) as client:
        response = await client.post(
            "/otel/v1/logs",
            content=b'{"resourceLogs":[]}',
            headers={"content-type": "application/x-protobuf"},
        )

    assert response.status_code == 202
    assert otel.forward_signals == [("logs", b'{"resourceLogs":[]}', "application/x-protobuf")]


async def test_otel_metrics_and_logs_proxy_enforce_limits_and_content_type() -> None:
    """Metrik- und Log-Routen nutzen dieselben 415-/413-Grenzen wie Traces."""
    otel = FakeOtelGateway()
    app = _make_app(otel=otel)

    async with _client(app) as client:
        metrics_oversized = await client.post(
            "/otel/v1/metrics",
            content=b"x" * (_MAX_OTEL_BYTES + 1),
            headers={"content-type": "application/json"},
        )
        logs_wrong_type = await client.post(
            "/otel/v1/logs",
            content=b"payload",
            headers={"content-type": "text/plain"},
        )

    assert metrics_oversized.status_code == 413
    assert logs_wrong_type.status_code == 415
    assert otel.forward_signals == []


async def test_health_reports_metric_and_log_counters() -> None:
    """Readiness meldet zusätzlich Metrik- und Log-Empfangszähler."""
    otel = FakeOtelGateway(
        status=CollectorStatus(
            healthy=True,
            accepted_spans=1,
            failed_spans=0,
            accepted_metric_points=5,
            accepted_log_records=7,
        )
    )
    app = _make_app(otel=otel)

    async with _client(app) as client:
        response = await client.get("/api/health")

    body = cast(dict[str, object], response.json())
    assert body["accepted_metric_points"] == 5
    assert body["accepted_log_records"] == 7


def _metric_points(
    reader: InMemoryMetricReader,
    name: str,
) -> list[Any]:
    """Sammelt alle Datenpunkte einer Metrik aus einem In-Memory-Reader."""
    points: list[Any] = []
    data = reader.get_metrics_data()
    if data is None:
        return points
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    points.extend(cast(Any, metric.data).data_points)
    return points


async def test_frontend_records_custom_metrics_and_structured_logs() -> None:
    """Frontend-Metriken und Logs werden pro Berechnung emittiert."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    log_exporter = InMemoryLogRecordExporter()
    logger_provider = LoggerProvider()
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    app = create_frontend_app(
        settings=_settings(),
        soap_client=FakeSoapClient(),
        mq_reader=FakeMqReader(),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=FakeUserRepository([_default_user()]),
        session_store=FakeSessionStore(_default_identity()),
        token_issuer=_token_issuer(),
        meter_provider=meter_provider,
        logger_provider=logger_provider,
    )
    try:
        async with _client(app) as client:
            response = await client.post(
                "/api/calculate",
                json={"operand_a": "12.5", "operator": "*", "operand_b": "4"},
            )

        counter_points = _metric_points(reader, "calculator.frontend.requests")
        histogram_points = _metric_points(reader, "calculator.frontend.mq_wait.duration")
        records = [entry.log_record for entry in log_exporter.get_finished_logs()]
    finally:
        meter_provider.shutdown()
        logger_provider.shutdown()

    assert response.status_code == 200
    assert any(
        point.attributes == {"operator": "*", "outcome": "ok"} and point.value == 1
        for point in counter_points
    )
    assert histogram_points
    assert any("Berechnungsanfrage" in str(record.body) for record in records)
    assert any("Berechnungsergebnis" in str(record.body) for record in records)


async def test_frontend_records_timeout_outcome_metric() -> None:
    """Eine Zeitüberschreitung wird als ``outcome=timeout`` gezählt."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    app = create_frontend_app(
        settings=_settings(),
        soap_client=FakeSoapClient(),
        mq_reader=FakeMqReader(error=ResultTimeoutError("kein Ergebnis")),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=FakeUserRepository([_default_user()]),
        session_store=FakeSessionStore(_default_identity()),
        token_issuer=_token_issuer(),
        meter_provider=meter_provider,
        logger_provider=LoggerProvider(),
    )
    try:
        async with _client(app) as client:
            response = await client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )
        counter_points = _metric_points(reader, "calculator.frontend.requests")
    finally:
        meter_provider.shutdown()

    assert response.status_code == 504
    assert any(
        point.attributes == {"operator": "+", "outcome": "timeout"} for point in counter_points
    )


# ---------------------------------------------------------------------------
# Health-Endpunkte
# ---------------------------------------------------------------------------


async def test_health_returns_db_mq_and_collector_details() -> None:
    """Readiness meldet ok sowie Collector-Zähler, wenn DB und Redis erreichbar sind."""
    otel = FakeOtelGateway(status=CollectorStatus(healthy=True, accepted_spans=42, failed_spans=0))
    app = _make_app(otel=otel)

    async with _client(app) as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "db": "ok",
        "mq": "ok",
        "collector_healthy": True,
        "accepted_spans": 42,
        "failed_spans": 0,
        "accepted_metric_points": 0,
        "accepted_log_records": 0,
    }


async def test_health_returns_503_when_database_is_down() -> None:
    """Ist die Datenbank nicht erreichbar, antwortet Readiness mit 503."""
    recent = FakeRecentReader([], ping_ok=False)
    app = _make_app(recent=recent)

    async with _client(app) as client:
        response = await client.get("/api/health")

    assert response.status_code == 503
    body = cast(dict[str, object], response.json())
    assert body["status"] == "degraded"
    assert body["db"] == "down"
    assert body["mq"] == "ok"
    assert "collector_healthy" in body


async def test_health_returns_503_when_redis_is_down() -> None:
    """Ist Redis nicht erreichbar, antwortet Readiness mit 503."""
    mq = FakeMqReader(ping_ok=False)
    app = _make_app(mq=mq)

    async with _client(app) as client:
        response = await client.get("/api/health")

    assert response.status_code == 503
    body = cast(dict[str, object], response.json())
    assert body["db"] == "ok"
    assert body["mq"] == "down"


async def test_healthz_is_lightweight_liveness() -> None:
    """Der Liveness-Endpunkt antwortet ohne Abhängigkeitsprüfung mit 200."""
    app = _make_app()

    async with _client(app) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


class _SlowRecentReader(FakeRecentReader):
    """Historien-Reader mit künstlich langsamem Readiness-Ping."""

    async def ping(self) -> bool:
        """Simuliert einen 50-ms-Datenbank-Ping."""
        await asyncio.sleep(0.05)
        return True


class _SlowMqReader(FakeMqReader):
    """MQ-Reader mit künstlich langsamem Readiness-Ping."""

    async def ping(self) -> bool:
        """Simuliert einen 50-ms-Redis-Ping."""
        await asyncio.sleep(0.05)
        return True


class _SlowOtelGateway(FakeOtelGateway):
    """Gateway mit künstlich langsamer Collector-Statusabfrage."""

    async def check_collector_status(self) -> CollectorStatus:
        """Simuliert eine 50-ms-Collector-Abfrage."""
        await asyncio.sleep(0.05)
        return self.status


async def test_health_probes_run_concurrently() -> None:
    """Drei 50-ms-Proben laufen parallel und benötigen zusammen deutlich unter 90 ms."""
    app = _make_app(
        recent=_SlowRecentReader(),
        mq=_SlowMqReader(),
        otel=_SlowOtelGateway(),
    )

    started = time.perf_counter()
    async with _client(app) as client:
        response = await client.get("/api/health")
    elapsed = time.perf_counter() - started

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert elapsed < 0.09, f"Readiness-Proben liefen seriell: {elapsed:.3f}s"


# ---------------------------------------------------------------------------
# BackendSoapClient
# ---------------------------------------------------------------------------


async def test_soap_client_sends_envelope_and_accepts_202() -> None:
    """Der SOAP-Client sendet korrekte Header und akzeptiert 202."""
    calculation_id = uuid4()
    command = SubmitCalculationCommand(
        calculation_id=calculation_id,
        operand_a="12.5",
        operator="*",
        operand_b="4",
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            202,
            content=build_submit_response_xml(calculation_id),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        await client.submit_calculation(command, _BEARER_VALUE)

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == "http://backend:8001/ws/calculator"
    assert request.headers["authorization"] == f"Bearer {_BEARER_VALUE}"
    assert request.headers["soapaction"] == f'"{SOAP_ACTION_SUBMIT}"'
    assert "text/xml" in request.headers["content-type"]
    assert str(calculation_id).encode() in request.content
    assert b"12.5" in request.content


async def test_soap_client_maps_fault_response_to_client_fault() -> None:
    """Eine SOAP-Fault-Antwort wird als ``SoapClientFaultError`` weitergereicht."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            content=build_soap_fault_xml("soapenv:Client", "Null ist nicht erlaubt."),
            headers={"content-type": "text/xml"},
        )

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapClientFaultError):
            await client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_maps_server_fault_to_envelope_error() -> None:
    """Ein ``soapenv:Server``-Fault wird als ``SoapEnvelopeError`` (502) gemeldet."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            content=build_soap_fault_xml("soapenv:Server", "Backend ausgefallen."),
            headers={"content-type": "text/xml"},
        )

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapEnvelopeError, match="Server-Fehler"):
            await client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_maps_connection_error_to_transport_error() -> None:
    """Ein Verbindungsfehler wird als ``SoapTransportError`` gemeldet."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Verbindung fehlgeschlagen", request=request)

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapTransportError):
            await client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_rejects_malformed_response_envelope() -> None:
    """Eine strukturell ungültige SOAP-Antwort wird als Envelope-Fehler gemeldet."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, content=b"<kein-soap/>")

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapEnvelopeError):
            await client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_rejects_unexpected_status() -> None:
    """Eine gültige Antwort mit unerwartetem Statuscode gilt als Protokollfehler."""

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=build_submit_response_xml(command.calculation_id))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapEnvelopeError):
            await client.submit_calculation(command, _BEARER_VALUE)


# ---------------------------------------------------------------------------
# ResultStreamReader
# ---------------------------------------------------------------------------


class FakeRedis:
    """Minimaler Redis-Ersatz für ``XREAD`` und ``PING``."""

    def __init__(
        self,
        response: list[tuple[str, list[tuple[str, dict[str, str]]]]] | None = None,
        *,
        ping_ok: bool = True,
    ) -> None:
        """Speichert XREAD-Antwort und Ping-Status."""
        self.response = response
        self.ping_ok = ping_ok
        self.calls: list[dict[str, object]] = []

    async def xread(
        self,
        streams: dict[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> list[tuple[str, list[tuple[str, dict[str, str]]]]] | None:
        """Zeichnet die XREAD-Parameter auf und liefert die Antwort."""
        self.calls.append({"streams": streams, "count": count, "block": block})
        return self.response

    async def ping(self) -> bool:
        """Liefert den konfigurierten Redis-Status."""
        return self.ping_ok


def _ok_payload(calculation_id: UUID) -> dict[str, str]:
    """Erzeugt ein Erfolgs-Payload im Format des Backend-Workers."""
    return {
        "status": "ok",
        "calculation_id": str(calculation_id),
        "operand_a": "12.5",
        "operator": "*",
        "operand_b": "4",
        "result": "50",
        "created_at": "2026-01-01T00:00:00+00:00",
        "traceparent": "",
    }


async def test_result_reader_returns_record_and_uses_block_timeout() -> None:
    """``await_result`` liest den Stream-Key mit BLOCK-Timeout und baut den Datensatz."""
    calculation_id = uuid4()
    key = f"calc:result:{calculation_id}"
    redis = FakeRedis(response=[(key, [("1-0", _ok_payload(calculation_id))])])
    reader = ResultStreamReader(redis)

    record = await reader.await_result(calculation_id, timeout_ms=777)

    assert record.calculation_id == calculation_id
    assert record.result == "50"
    assert redis.calls == [{"streams": {key: "0-0"}, "count": 1, "block": 777}]


async def test_result_reader_maps_error_status_to_backend_error() -> None:
    """``status=error`` wird als ``BackendComputationError`` gemeldet."""
    calculation_id = uuid4()
    key = f"calc:result:{calculation_id}"
    redis = FakeRedis(
        response=[
            (
                key,
                [
                    (
                        "1-0",
                        {
                            "status": "error",
                            "error_code": "INTERNAL_ERROR",
                            "detail": "Berechnung fehlgeschlagen",
                            "traceparent": "",
                        },
                    )
                ],
            )
        ]
    )
    reader = ResultStreamReader(redis)

    with pytest.raises(BackendComputationError, match="Berechnung fehlgeschlagen"):
        await reader.await_result(calculation_id)


async def test_result_reader_maps_invalid_record_fields_to_backend_error() -> None:
    """Ungültige Stream-Felder werden als ``BackendComputationError`` gemeldet."""
    calculation_id = uuid4()
    key = f"calc:result:{calculation_id}"
    payload = _ok_payload(calculation_id)
    payload["calculation_id"] = "keine-uuid"
    redis = FakeRedis(response=[(key, [("1-0", payload)])])
    reader = ResultStreamReader(redis)

    with pytest.raises(BackendComputationError, match="ungültige Berechnungsfelder"):
        await reader.await_result(calculation_id)


async def test_result_reader_empty_response_is_timeout() -> None:
    """Ein leeres XREAD-Ergebnis wird als ``ResultTimeoutError`` gemeldet."""
    redis = FakeRedis(response=None)
    reader = ResultStreamReader(redis)

    with pytest.raises(ResultTimeoutError):
        await reader.await_result(uuid4(), timeout_ms=5)


async def test_result_reader_ping_reports_redis_status() -> None:
    """``ping`` meldet den Redis-Status und schluckt Verbindungsfehler."""
    assert await ResultStreamReader(FakeRedis(ping_ok=True)).ping() is True
    assert await ResultStreamReader(FakeRedis(ping_ok=False)).ping() is False


# ---------------------------------------------------------------------------
# OtelGateway
# ---------------------------------------------------------------------------


async def test_otel_gateway_forwards_payload_and_status() -> None:
    """Das Gateway leitet Payload samt Content-Type weiter und liefert den Status."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(202)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        gateway = OtelGateway(
            http_client,
            traces_url="http://otel-collector:4318/v1/traces",
            health_url="http://otel-collector:13133/",
            metrics_url="http://otel-collector:8888/metrics",
        )
        status = await gateway.forward_signal(
            "traces",
            b"otlp-bytes",
            "application/x-protobuf",
            "collector-token",
        )

    assert status.status_code == 202
    assert len(captured) == 1
    assert str(captured[0].url) == "http://otel-collector:4318/v1/traces"
    assert captured[0].headers["content-type"] == "application/x-protobuf"
    assert captured[0].headers["authorization"] == "Bearer collector-token"
    assert captured[0].content == b"otlp-bytes"


async def test_otel_gateway_forward_signal_passes_body_and_content_encoding() -> None:
    """Der Collector-Body wird roh samt Content-Encoding zurückgegeben."""
    plain = b"collector-antwort"
    compressed = gzip.compress(plain)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=compressed,
            headers={"content-encoding": "gzip"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        gateway = OtelGateway(
            http_client,
            traces_url="http://otel-collector:4318/v1/traces",
            health_url="http://otel-collector:13133/",
            metrics_url="http://otel-collector:8888/metrics",
        )
        result = await gateway.forward_signal(
            "traces",
            b"otlp-bytes",
            "application/x-protobuf",
            "collector-token",
        )

    assert result.status_code == 200
    assert result.body == compressed
    assert result.content_encoding == "gzip"


async def test_otel_gateway_forward_signal_keeps_upstream_error_status_and_body() -> None:
    """Ein 4xx/5xx des Collectors bleibt samt Body sichtbar."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, content=b"collector nicht bereit")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        gateway = OtelGateway(
            http_client,
            traces_url="http://otel-collector:4318/v1/traces",
            health_url="http://otel-collector:13133/",
            metrics_url="http://otel-collector:8888/metrics",
        )
        result = await gateway.forward_signal(
            "traces",
            b"otlp-bytes",
            "application/x-protobuf",
            "collector-token",
        )

    assert result.status_code == 503
    assert result.body == b"collector nicht bereit"
    assert result.content_encoding is None


async def test_otel_gateway_forward_signal_sends_bearer_per_signal() -> None:
    """Metrik- und Log-Weiterleitung tragen jeweils ihren Bearer-Token."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        gateway = OtelGateway(
            http_client,
            traces_url="http://otel-collector:4318/v1/traces",
            health_url="http://otel-collector:13133/",
            metrics_url="http://otel-collector:8888/metrics",
        )
        await gateway.forward_signal("metrics", b"m", "application/json", "metric-token")
        await gateway.forward_signal("logs", b"l", "application/x-protobuf", "log-token")

    assert [request.headers["authorization"] for request in captured] == [
        "Bearer metric-token",
        "Bearer log-token",
    ]
    assert str(captured[0].url) == "http://otel-collector:4318/v1/metrics"
    assert str(captured[1].url) == "http://otel-collector:4318/v1/logs"


async def test_otel_gateway_maps_transport_error() -> None:
    """Ein Transportfehler wird als ``OtelGatewayUnavailableError`` gemeldet."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Collector nicht erreichbar", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        gateway = OtelGateway(
            http_client,
            traces_url="http://otel-collector:4318/v1/traces",
            health_url="http://otel-collector:13133/",
            metrics_url="http://otel-collector:8888/metrics",
        )
        with pytest.raises(OtelGatewayUnavailableError):
            await gateway.forward_signal("traces", b"{}", "application/json", "collector-token")


async def test_otel_gateway_parses_health_and_span_metrics() -> None:
    """Health-Status und Span-Zähler werden aus Collector-Endpunkten gelesen."""
    metrics = "\n".join(
        [
            "# HELP otelcol_receiver_accepted_spans Akzeptierte Spans",
            'otelcol_receiver_accepted_spans{receiver="otlp"} 7',
            'otelcol_receiver_accepted_spans{receiver="otlp/2"} 3',
            "otelcol_exporter_send_failed_spans 1",
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(200, text="Server available")
        if request.url.path == "/metrics":
            return httpx.Response(200, text=metrics)
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        gateway = OtelGateway(
            http_client,
            traces_url="http://otel-collector:4318/v1/traces",
            health_url="http://otel-collector:13133/",
            metrics_url="http://otel-collector:8888/metrics",
        )
        status = await gateway.check_collector_status()

    assert status == CollectorStatus(healthy=True, accepted_spans=10, failed_spans=1)


async def test_otel_gateway_reports_unhealthy_collector() -> None:
    """Ist der Health-Endpunkt nicht erreichbar, gilt der Collector als unhealthy."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Collector nicht erreichbar", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        gateway = OtelGateway(
            http_client,
            traces_url="http://otel-collector:4318/v1/traces",
            health_url="http://otel-collector:13133/",
            metrics_url="http://otel-collector:8888/metrics",
        )
        status = await gateway.check_collector_status()

    assert status == CollectorStatus(healthy=False, accepted_spans=0, failed_spans=0)


async def test_otel_gateway_checks_health_and_metrics_concurrently_without_spans() -> None:
    """Health- und Metrik-Scrape laufen parallel und erzeugen keine Client-Spans."""

    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        if request.url.path == "/":
            return httpx.Response(200, text="Server available")
        return httpx.Response(200, text="")

    provider, exporter = _tracing_provider()
    HTTPXClientInstrumentor().instrument(tracer_provider=provider)
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
            gateway = OtelGateway(
                http_client,
                traces_url="http://otel-collector:4318/v1/traces",
                health_url="http://otel-collector:13133/",
                metrics_url="http://otel-collector:8888/metrics",
            )
            started = time.perf_counter()
            status = await gateway.check_collector_status()
            elapsed = time.perf_counter() - started
        client_spans = _client_spans(exporter)
    finally:
        HTTPXClientInstrumentor().uninstrument()
        provider.shutdown()

    assert status.healthy is True
    assert elapsed < 0.09, f"Collector-Proben liefen seriell: {elapsed:.3f}s"
    assert client_spans == []


class FakePool:
    """Minimaler asyncpg-Pool-Ersatz für ``fetch`` und ``fetchval``."""

    def __init__(self, rows: list[dict[str, object]]) -> None:
        """Speichert die zurückzugebenden Zeilen."""
        self.rows = rows
        self.queries: list[str] = []

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Zeichnet die Abfrage auf und liefert die vorbereiteten Zeilen."""
        del args
        self.queries.append(query)
        return self.rows

    async def fetchval(self, query: str, *args: object) -> object:
        """Zeichnet die Abfrage auf und liefert ``1`` als Ping-Ergebnis."""
        del args
        self.queries.append(query)
        return 1


def test_fake_pool_matches_database_protocol() -> None:
    """Der Test-Fake erfüllt das strukturelle ``DatabasePool``-Protokoll."""
    pool: DatabasePool = FakePool([])
    assert pool is not None


# ---------------------------------------------------------------------------
# Selbsttracing von /otel/**
# ---------------------------------------------------------------------------


def _tracing_provider() -> tuple[TracerProvider, InMemorySpanExporter]:
    """Erzeugt einen Provider, der alle Spans sofort im Speicher sammelt."""
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider, exporter


def _server_span_names(exporter: InMemorySpanExporter) -> list[str]:
    """Liefert die Namen aller beendeten SERVER-Spans."""
    return [span.name for span in exporter.get_finished_spans() if span.kind == SpanKind.SERVER]


def _client_spans(exporter: InMemorySpanExporter) -> list[str]:
    """Liefert die Namen aller beendeten CLIENT-Spans."""
    return [span.name for span in exporter.get_finished_spans() if span.kind == SpanKind.CLIENT]


async def _start_loopback_otlp_sink() -> tuple[asyncio.AbstractServer, str]:
    """Startet einen OTLP-Sink auf dem Loopback-Interface und liefert seine URL.

    ``HTTPXClientInstrumentor`` umhüllt ausschließlich die echte
    ``AsyncHTTPTransport``-Klasse. Ein ``MockTransport`` würde den Instrumentor
    daher umgehen; der Loopback-Server stellt einen echten HTTP-Transport ohne
    Zugriff auf das externe Netz bereit.
    """

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        header_blob = await reader.readuntil(b"\r\n\r\n")
        content_length = 0
        for line in header_blob.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                content_length = int(line.split(b":", 1)[1])
        if content_length:
            await reader.readexactly(content_length)
        writer.write(b"HTTP/1.1 202 Accepted\r\ncontent-length: 0\r\nconnection: close\r\n\r\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, host="localhost", port=0, family=socket.AF_INET)
    sockets = server.sockets
    assert sockets
    address = sockets[0].getsockname()
    return server, f"http://localhost:{int(address[1])}/v1/traces"


async def test_otel_routes_are_not_traced_while_api_routes_are() -> None:
    """``/otel/**`` erzeugt keine ASGI-Spans; die REST-API bleibt instrumentiert."""
    provider, exporter = _tracing_provider()
    app = create_frontend_app(
        settings=FrontendSettings(
            enable_grpc_relay=False,
            enable_trace_export=False,
            enable_instrumentation=True,
        ),
        tracer_provider=provider,
    )
    try:
        async with _client(app) as client:
            traces_response = await client.post(
                "/otel/v1/traces",
                content=b'{"resourceSpans":[]}',
                headers={"content-type": "application/json"},
            )
            unknown_response = await client.get("/otel/unknown")
            history_response = await client.get("/api/history")
            calculate_response = await client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )
        server_span_names = _server_span_names(exporter)
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        HTTPXClientInstrumentor().uninstrument()
        AsyncPGInstrumentor().uninstrument()  # pyright: ignore[reportUnknownMemberType]
        RedisInstrumentor().uninstrument()  # pyright: ignore[reportUnknownMemberType]
        provider.shutdown()

    # Ohne injizierte Randdienste antworten die Endpunkte mit 503; der 404-Pfad
    # bleibt ein 404. Entscheidend ist ausschließlich die Span-Erzeugung.
    assert traces_response.status_code == 503
    assert unknown_response.status_code == 404
    assert history_response.status_code == 503
    assert calculate_response.status_code == 503
    assert sorted(server_span_names) == ["GET /api/history", "POST /api/calculate"]


async def test_auth_discovery_routes_are_not_traced_while_api_routes_are() -> None:
    """``/auth/jwks`` und ``/auth/workload-token`` erzeugen keine ASGI-Spans."""
    provider, exporter = _tracing_provider()
    app = create_frontend_app(
        settings=FrontendSettings(
            enable_grpc_relay=False,
            enable_trace_export=False,
            enable_instrumentation=True,
        ),
        tracer_provider=provider,
    )
    try:
        async with _client(app) as client:
            jwks_response = await client.get("/auth/jwks")
            token_response = await client.post(
                "/auth/workload-token",
                data={"grant_type": "client_credentials"},
            )
            health_response = await client.get("/healthz")
            history_response = await client.get("/api/history")
        server_span_names = _server_span_names(exporter)
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        HTTPXClientInstrumentor().uninstrument()
        AsyncPGInstrumentor().uninstrument()  # pyright: ignore[reportUnknownMemberType]
        RedisInstrumentor().uninstrument()  # pyright: ignore[reportUnknownMemberType]
        provider.shutdown()

    # Ohne injizierte Randdienste antworten die Endpunkte mit 503 (jwks nur
    # ohne gebundenen Aussteller) bzw. 200. Entscheidend ist die Span-Erzeugung:
    # Auth-Pfade und /healthz bleiben stumm, die REST-API bleibt instrumentiert.
    assert jwks_response.status_code == 503
    assert token_response.status_code == 503
    assert health_response.status_code == 200
    assert history_response.status_code == 503
    assert server_span_names == ["GET /api/history"]


async def test_forward_signal_suppresses_httpx_client_spans() -> None:
    """Die OTLP-Weiterleitung erzeugt trotz aktivem HTTPX-Instrumentor keinen Span."""
    provider, exporter = _tracing_provider()
    server: asyncio.AbstractServer | None = None
    HTTPXClientInstrumentor().instrument(tracer_provider=provider)
    try:
        server, traces_url = await _start_loopback_otlp_sink()
        probe_url = f"{traces_url.rsplit('/v1/traces', 1)[0]}/probe"
        async with httpx.AsyncClient(timeout=5.0, trust_env=False) as probe:
            await probe.get(probe_url)
        probe_spans = _client_spans(exporter)
        exporter.clear()

        async with httpx.AsyncClient(timeout=5.0, trust_env=False) as http_client:
            gateway = OtelGateway(
                http_client,
                traces_url=traces_url,
                health_url="http://otel-collector:13133/",
                metrics_url="http://otel-collector:8888/metrics",
            )
            status = await gateway.forward_signal(
                "traces",
                b'{"resourceSpans":[]}',
                "application/json",
                "collector-token",
            )
        forwarding_spans = _client_spans(exporter)
    finally:
        HTTPXClientInstrumentor().uninstrument()
        if server is not None:
            server.close()
            await server.wait_closed()
        provider.shutdown()

    assert probe_spans == ["GET"]
    assert status.status_code == 202
    assert forwarding_spans == []


async def test_lifespan_seeds_configured_users_once() -> None:
    """Der Lifespan legt konfigurierte Startnutzer einmalig über das Repository an."""
    repository = FakeUserRepository()
    settings = FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
        seed_admin_password="admin-geheim",
        seed_user1_password="user1-geheim",
    )
    app = create_frontend_app(
        settings=settings,
        soap_client=FakeSoapClient(),
        mq_reader=FakeMqReader(),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=repository,
        session_store=FakeSessionStore(_default_identity()),
        token_issuer=_token_issuer(),
    )

    async with app.router.lifespan_context(app):
        pass

    assert [call[0] for call in repository.created] == ["admin", "user1"]
    assert [call[2] for call in repository.created] == ["admin", "user"]
    assert all(call[1] != "admin-geheim" for call in repository.created)
