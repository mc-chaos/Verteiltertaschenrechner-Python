#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_observability.py
# Testing: pytest tests/unit/test_frontend_observability.py
# Frameworks: ruff, pytest
"""Unit-Tests für Metriken, strukturierte Logs und OTel-Zähler im Frontend."""

from typing import cast

from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from services.frontend.app import create_frontend_app
from services.frontend.mq_reader import ResultTimeoutError
from services.frontend.otel_gateway import CollectorStatus
from tests.unit.support import (
    FakeMqReader,
    FakeOtelGateway,
    FakeRecentReader,
    FakeSessionStore,
    FakeSoapClient,
    FakeUserRepository,
    client,
    default_identity,
    default_user,
    frontend_settings,
    issuer,
    make_app,
    metric_points,
)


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
    app = make_app(otel=otel)

    async with client(app) as http_client:
        response = await http_client.get("/api/health")

    body = cast(dict[str, object], response.json())
    assert body["accepted_metric_points"] == 5
    assert body["accepted_log_records"] == 7


async def test_frontend_records_custom_metrics_and_structured_logs() -> None:
    """Frontend-Metriken und Logs werden pro Berechnung emittiert."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    log_exporter = InMemoryLogRecordExporter()
    logger_provider = LoggerProvider()
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    app = create_frontend_app(
        settings=frontend_settings(),
        soap_client=FakeSoapClient(),
        mq_reader=FakeMqReader(),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=FakeUserRepository([default_user()]),
        session_store=FakeSessionStore(default_identity()),
        token_issuer=issuer(),
        meter_provider=meter_provider,
        logger_provider=logger_provider,
    )
    try:
        async with client(app) as http_client:
            response = await http_client.post(
                "/api/calculate",
                json={"operand_a": "12.5", "operator": "*", "operand_b": "4"},
            )

        counter_points = metric_points(reader, "calculator.frontend.requests")
        histogram_points = metric_points(reader, "calculator.frontend.mq_wait.duration")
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
    assert any("Berechnungsanfrage" in str(entry.body) for entry in records)
    assert any("Berechnungsergebnis" in str(entry.body) for entry in records)


async def test_frontend_records_timeout_outcome_metric() -> None:
    """Eine Zeitüberschreitung wird als ``outcome=timeout`` gezählt."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    app = create_frontend_app(
        settings=frontend_settings(),
        soap_client=FakeSoapClient(),
        mq_reader=FakeMqReader(error=ResultTimeoutError("kein Ergebnis")),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=FakeUserRepository([default_user()]),
        session_store=FakeSessionStore(default_identity()),
        token_issuer=issuer(),
        meter_provider=meter_provider,
        logger_provider=LoggerProvider(),
    )
    try:
        async with client(app) as http_client:
            response = await http_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )
        counter_points = metric_points(reader, "calculator.frontend.requests")
    finally:
        meter_provider.shutdown()

    assert response.status_code == 504
    assert any(
        point.attributes == {"operator": "+", "outcome": "timeout"} for point in counter_points
    )
