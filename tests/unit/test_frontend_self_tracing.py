#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_self_tracing.py
# Testing: pytest tests/unit/test_frontend_self_tracing.py
# Frameworks: ruff, pytest
"""Unit-Tests für die Selbsttracing-Grenzen des Frontend-Service."""

import asyncio
import socket

import httpx
from opentelemetry.instrumentation.asyncpg import (  # pyright: ignore[reportMissingTypeStubs]
    AsyncPGInstrumentor,
)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor

from services.frontend.app import create_frontend_app
from services.frontend.config import FrontendSettings
from services.frontend.otel_gateway import OtelGateway
from tests.unit.support import (
    client,
    client_spans,
    server_span_names,
    tracing_provider,
)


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
    provider, exporter = tracing_provider()
    app = create_frontend_app(
        settings=FrontendSettings(
            enable_grpc_relay=False,
            enable_trace_export=False,
            enable_instrumentation=True,
        ),
        tracer_provider=provider,
    )
    try:
        async with client(app) as http_client:
            traces_response = await http_client.post(
                "/otel/v1/traces",
                content=b'{"resourceSpans":[]}',
                headers={"content-type": "application/json"},
            )
            unknown_response = await http_client.get("/otel/unknown")
            history_response = await http_client.get("/api/history")
            calculate_response = await http_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )
        names = server_span_names(exporter)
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
    assert sorted(names) == ["GET /api/history", "POST /api/calculate"]


async def test_auth_discovery_routes_are_not_traced_while_api_routes_are() -> None:
    """``/auth/jwks`` und ``/auth/workload-token`` erzeugen keine ASGI-Spans."""
    provider, exporter = tracing_provider()
    app = create_frontend_app(
        settings=FrontendSettings(
            enable_grpc_relay=False,
            enable_trace_export=False,
            enable_instrumentation=True,
        ),
        tracer_provider=provider,
    )
    try:
        async with client(app) as http_client:
            jwks_response = await http_client.get("/auth/jwks")
            token_response = await http_client.post(
                "/auth/workload-token",
                data={"grant_type": "client_credentials"},
            )
            health_response = await http_client.get("/healthz")
            history_response = await http_client.get("/api/history")
        names = server_span_names(exporter)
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
    assert names == ["GET /api/history"]


async def test_forward_signal_suppresses_httpx_client_spans() -> None:
    """Die OTLP-Weiterleitung erzeugt trotz aktivem HTTPX-Instrumentor keinen Span."""
    provider, exporter = tracing_provider()
    server: asyncio.AbstractServer | None = None
    HTTPXClientInstrumentor().instrument(tracer_provider=provider)
    try:
        server, traces_url = await _start_loopback_otlp_sink()
        probe_url = f"{traces_url.rsplit('/v1/traces', 1)[0]}/probe"
        async with httpx.AsyncClient(timeout=5.0, trust_env=False) as probe:
            await probe.get(probe_url)
        probe_spans = client_spans(exporter)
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
        forwarding_spans = client_spans(exporter)
    finally:
        HTTPXClientInstrumentor().uninstrument()
        if server is not None:
            server.close()
            await server.wait_closed()
        provider.shutdown()

    assert probe_spans == ["GET"]
    assert status.status_code == 202
    assert forwarding_spans == []
