#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_health_api.py
# Testing: pytest tests/unit/test_frontend_health_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für Readiness (``/api/health``) und Liveness (``/healthz``)."""

import asyncio
import time
from typing import cast

from services.frontend.otel_gateway import CollectorStatus
from tests.unit.support import (
    FakeMqReader,
    FakeOtelGateway,
    FakeRecentReader,
    client,
    make_app,
)


async def test_health_returns_db_mq_and_collector_details() -> None:
    """Readiness meldet ok sowie Collector-Zähler, wenn DB und Redis erreichbar sind."""
    otel = FakeOtelGateway(
        status=CollectorStatus(
            healthy=True,
            accepted_spans=42,
            failed_spans=0,
            refused_spans=4,
            accepted_spans_by_receiver={"otlp/grpc": 40, "otlp/http": 2},
        )
    )
    app = make_app(otel=otel)

    async with client(app) as http_client:
        response = await http_client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "db": "ok",
        "mq": "ok",
        "collector_healthy": True,
        "accepted_spans": 42,
        "accepted_spans_by_receiver": {"otlp/grpc": 40, "otlp/http": 2},
        "failed_spans": 0,
        "refused_spans": 4,
        "accepted_metric_points": 0,
        "accepted_log_records": 0,
    }


async def test_health_returns_503_when_database_is_down() -> None:
    """Ist die Datenbank nicht erreichbar, antwortet Readiness mit 503."""
    recent = FakeRecentReader([], ping_ok=False)
    app = make_app(recent=recent)

    async with client(app) as http_client:
        response = await http_client.get("/api/health")

    assert response.status_code == 503
    body = cast(dict[str, object], response.json())
    assert body["status"] == "degraded"
    assert body["db"] == "down"
    assert body["mq"] == "ok"
    assert "collector_healthy" in body


async def test_health_returns_503_when_redis_is_down() -> None:
    """Ist Redis nicht erreichbar, antwortet Readiness mit 503."""
    mq = FakeMqReader(ping_ok=False)
    app = make_app(mq=mq)

    async with client(app) as http_client:
        response = await http_client.get("/api/health")

    assert response.status_code == 503
    body = cast(dict[str, object], response.json())
    assert body["db"] == "ok"
    assert body["mq"] == "down"


async def test_healthz_is_lightweight_liveness() -> None:
    """Der Liveness-Endpunkt antwortet ohne Abhängigkeitsprüfung mit 200."""
    app = make_app()

    async with client(app) as http_client:
        response = await http_client.get("/healthz")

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
    app = make_app(
        recent=_SlowRecentReader(),
        mq=_SlowMqReader(),
        otel=_SlowOtelGateway(),
    )

    started = time.perf_counter()
    async with client(app) as http_client:
        response = await http_client.get("/api/health")
    elapsed = time.perf_counter() - started

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert elapsed < 0.09, f"Readiness-Proben liefen seriell: {elapsed:.3f}s"
