#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_runtime.py
# Testing: pytest tests/unit/test_frontend_runtime.py
# Frameworks: ruff, pytest
"""Unit-Tests für den Frontend-Lifespan: Relay, Clients und Startnutzer."""

from collections.abc import Awaitable, Callable
from typing import cast

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import httpx
import pytest
import redis.asyncio as redis_asyncio
from opentelemetry.sdk.trace import TracerProvider

from services.frontend.app import (
    FrontendServices,
    _start_runtime,  # pyright: ignore[reportPrivateUsage]
    create_frontend_app,
)
from services.frontend.config import FrontendSettings
from services.frontend.soap_client import BackendSoapClient
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.otel import AsyncTcpRelay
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
        session_store=FakeSessionStore(default_identity()),
        token_issuer=issuer(),
    )

    async with app.router.lifespan_context(app):
        pass

    assert [call[0] for call in repository.created] == ["admin", "user1"]
    assert [call[2] for call in repository.created] == ["admin", "user"]
    assert all(call[1] != "admin-geheim" for call in repository.created)
