#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_otel_proxy.py
# Testing: pytest tests/unit/test_frontend_otel_proxy.py
# Frameworks: ruff, pytest
"""Unit-Tests für die OTLP-Proxy-Routen ``/otel/v1/**`` im Frontend-Service."""

import gzip
from collections.abc import AsyncIterator

from services.frontend.otel_gateway import OtelGatewayUnavailableError
from tests.unit.support import (
    FakeOtelGateway,
    FakeRateLimiter,
    client,
    make_app,
)

_MAX_OTEL_BYTES = 262_144


async def _oversized_chunks() -> AsyncIterator[bytes]:
    """Liefert einen übergroßen OTLP-Body als Chunked-Transfer."""
    yield b"a" * 200_000
    yield b"b" * 70_000


async def test_otel_proxy_rejects_oversized_payload() -> None:
    """Ein Payload über 256 KiB wird mit 413 abgewiesen und nicht weitergeleitet."""
    otel = FakeOtelGateway()
    app = make_app(otel=otel)

    async with client(app) as http_client:
        response = await http_client.post(
            "/otel/v1/traces",
            content=b"x" * (_MAX_OTEL_BYTES + 1),
            headers={"content-type": "application/x-protobuf"},
        )

    assert response.status_code == 413
    assert otel.forward_calls == []


async def test_otel_proxy_rejects_oversized_chunked_payload() -> None:
    """Auch ein übergroßer Chunked-Body ohne Content-Length liefert 413."""
    otel = FakeOtelGateway()
    app = make_app(otel=otel)

    async with client(app) as http_client:
        response = await http_client.post(
            "/otel/v1/traces",
            content=_oversized_chunks(),
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 413
    assert otel.forward_calls == []


async def test_otel_proxy_forwards_valid_payload() -> None:
    """Ein gültiger OTLP-Payload wird mit Content-Type weitergereicht."""
    otel = FakeOtelGateway(forward_status=202)
    app = make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())
    payload = b'{"resourceSpans":[]}'

    async with client(app) as http_client:
        response = await http_client.post(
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
    app = make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with client(app) as http_client:
        response = await http_client.post(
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
    app = make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with client(app) as http_client:
        response = await http_client.post(
            "/otel/v1/traces",
            content=b"{}",
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 503
    assert response.content == b"collector nicht bereit"


async def test_otel_proxy_rejects_unsupported_content_type() -> None:
    """Nicht-OTLP-Content-Types werden mit 415 abgewiesen."""
    otel = FakeOtelGateway()
    app = make_app(otel=otel)

    async with client(app) as http_client:
        response = await http_client.post(
            "/otel/v1/traces",
            content=b"payload",
            headers={"content-type": "text/plain"},
        )

    assert response.status_code == 415
    assert otel.forward_calls == []


async def test_otel_proxy_maps_unreachable_collector_to_502() -> None:
    """Ist der Collector nicht erreichbar, antwortet das Gateway mit 502."""
    otel = FakeOtelGateway(forward_error=OtelGatewayUnavailableError("Collector nicht erreichbar"))
    app = make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with client(app) as http_client:
        response = await http_client.post(
            "/otel/v1/traces",
            content=b"{}",
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 502


async def test_otel_proxy_rejects_non_post_methods() -> None:
    """Andere HTTP-Methoden auf dem OTLP-Pfad liefern 405."""
    app = make_app()

    async with client(app) as http_client:
        response = await http_client.get("/otel/v1/traces")

    assert response.status_code == 405


async def test_otel_metrics_proxy_forwards_valid_payload() -> None:
    """``/otel/v1/metrics`` reicht den Payload als Metrik-Signal weiter."""
    otel = FakeOtelGateway(forward_status=200)
    app = make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with client(app) as http_client:
        response = await http_client.post(
            "/otel/v1/metrics",
            content=b'{"resourceMetrics":[]}',
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 200
    assert otel.forward_signals == [("metrics", b'{"resourceMetrics":[]}', "application/json")]


async def test_otel_logs_proxy_forwards_valid_payload() -> None:
    """``/otel/v1/logs`` reicht den Payload als Log-Signal weiter."""
    otel = FakeOtelGateway(forward_status=202)
    app = make_app(otel=otel, otlp_rate_limiter=FakeRateLimiter())

    async with client(app) as http_client:
        response = await http_client.post(
            "/otel/v1/logs",
            content=b'{"resourceLogs":[]}',
            headers={"content-type": "application/x-protobuf"},
        )

    assert response.status_code == 202
    assert otel.forward_signals == [("logs", b'{"resourceLogs":[]}', "application/x-protobuf")]


async def test_otel_metrics_and_logs_proxy_enforce_limits_and_content_type() -> None:
    """Metrik- und Log-Routen nutzen dieselben 415-/413-Grenzen wie Traces."""
    otel = FakeOtelGateway()
    app = make_app(otel=otel)

    async with client(app) as http_client:
        metrics_oversized = await http_client.post(
            "/otel/v1/metrics",
            content=b"x" * (_MAX_OTEL_BYTES + 1),
            headers={"content-type": "application/json"},
        )
        logs_wrong_type = await http_client.post(
            "/otel/v1/logs",
            content=b"payload",
            headers={"content-type": "text/plain"},
        )

    assert metrics_oversized.status_code == 413
    assert logs_wrong_type.status_code == 415
    assert otel.forward_signals == []
