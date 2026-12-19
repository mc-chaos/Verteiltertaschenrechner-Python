#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_otel_gateway.py
# Testing: pytest tests/unit/test_frontend_otel_gateway.py
# Frameworks: ruff, pytest
"""Unit-Tests für :class:`OtelGateway` im Frontend-Service."""

import asyncio
import gzip
import time

import httpx
import pytest
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

from services.frontend.otel_gateway import (
    CollectorStatus,
    OtelGateway,
    OtelGatewayUnavailableError,
)
from tests.unit.support import client_spans, tracing_provider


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

    assert status == CollectorStatus(
        healthy=True,
        accepted_spans=10,
        failed_spans=1,
        accepted_spans_by_receiver={"otlp": 7, "otlp/2": 3},
    )


async def test_otel_gateway_breaks_down_accepted_spans_per_receiver() -> None:
    """Akzeptierte Spans werden je ``receiver``-Label aufgeschlüsselt, das Aggregat bleibt."""
    metrics = "\n".join(
        [
            "# HELP otelcol_receiver_accepted_spans Akzeptierte Spans",
            'otelcol_receiver_accepted_spans{receiver="otlp/grpc",transport="grpc"} 4',
            'otelcol_receiver_accepted_spans{receiver="otlp/grpc",transport="http"} 2',
            'otelcol_receiver_accepted_spans{receiver="otlp/http"} 5',
            'otelcol_receiver_accepted_metric_points{receiver="otlp"} 9',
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

    assert status.accepted_spans == 11
    assert status.accepted_spans_by_receiver == {"otlp/grpc": 6, "otlp/http": 5}


async def test_otel_gateway_counts_receiver_refused_spans() -> None:
    """Receiver-Refusals werden über alle Label-Kombinationen summiert und getrennt geführt."""
    metrics = "\n".join(
        [
            "# HELP otelcol_receiver_refused_spans Abgelehnte Spans",
            'otelcol_receiver_refused_spans{receiver="otlp",transport="grpc"} 2',
            'otelcol_receiver_refused_spans{receiver="otlp/pg",transport="http"} 3',
            'otelcol_receiver_accepted_spans{receiver="otlp"} 7',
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

    assert status == CollectorStatus(
        healthy=True,
        accepted_spans=7,
        failed_spans=1,
        refused_spans=5,
        accepted_spans_by_receiver={"otlp": 7},
    )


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

    provider, exporter = tracing_provider()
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
        spans = client_spans(exporter)
    finally:
        HTTPXClientInstrumentor().uninstrument()
        provider.shutdown()

    assert status.healthy is True
    assert elapsed < 0.09, f"Collector-Proben liefen seriell: {elapsed:.3f}s"
    assert spans == []
