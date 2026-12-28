#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_backend_telemetry.py
# Testing: pytest tests/unit/test_backend_telemetry.py
# Frameworks: ruff, pytest, opentelemetry, httpx

"""Unit-Tests für die Backend-Telemetrie (TASK-58).

Geprüft werden create_backend_telemetry (Instrumentnamen, Units, Attribute,
injizierte und eigene Provider), die httpx-Instrumentierung mit
traceparent-Propagation sowie der Dispatch-Span und die Fehlermetriken des
Workers. Alle Zugriffe laufen über In-Memory-Exporter und benannte Fakes.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar, Final, cast
from uuid import UUID

import httpx
import pytest
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    Histogram,
    HistogramDataPoint,
    InMemoryMetricReader,
    Metric,
    NumberDataPoint,
    Sum,
)
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from services.backend import telemetry as backend_telemetrie
from services.backend.calc_client import CalculationUnavailableError
from services.backend.config import BackendSettings
from services.backend.telemetry import activate_httpx_instrumentation, create_backend_telemetry
from services.backend.worker import CalculationWorker
from services.shared.decimal_math import Operator
from services.shared.models import CalculationRecord, SubmitCalculationCommand

UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
CREATED_AT: Final[datetime] = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
COUNTER_NAME: Final[str] = "calculator.backend.calculations"
HISTOGRAMM_NAME: Final[str] = "calculator.backend.compute.duration"


class FakeCalculationClient:
    """Benannte Client-Attrappe: liefert ein Ergebnis oder wirft einen Dispatch-Fehler."""

    def __init__(self, fehler: Exception | None = None) -> None:
        """Initialisiert die Attrappe mit optionalem Fehler."""
        self.fehler = fehler
        self.aufrufe: list[tuple[Operator, str, str]] = []

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Protokolliert den Aufruf und liefert Ergebnis oder Fehler."""
        self.aufrufe.append((operator, operand_a, operand_b))
        if self.fehler is not None:
            raise self.fehler
        return "8.5"


class FakeRepository:
    """Benannte Repository-Attrappe: protokolliert Inserts und liefert created_at."""

    def __init__(self) -> None:
        """Initialisiert die Attrappe mit leerem Aufrufprotokoll."""
        self.aufrufe: list[tuple[SubmitCalculationCommand, Decimal, str, str]] = []

    async def insert_calculation(
        self,
        command: SubmitCalculationCommand,
        result: Decimal,
        owner_sub: str,
        owner_name: str,
    ) -> datetime:
        """Protokolliert den Insert und liefert den festen Zeitstempel."""
        self.aufrufe.append((command, result, owner_sub, owner_name))
        return CREATED_AT


class FakePublisher:
    """Benannte Publisher-Attrappe: protokolliert Erfolgs- und Fehler-Publishes."""

    def __init__(self) -> None:
        """Initialisiert die Attrappe mit leeren Protokollen."""
        self.erfolge: list[tuple[CalculationRecord, str]] = []
        self.fehler_aufrufe: list[tuple[UUID, str, str]] = []

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Protokolliert den Erfolgs-Publish."""
        self.erfolge.append((record, traceparent))

    async def publish_error(self, calculation_id: UUID, detail: str, traceparent: str) -> None:
        """Protokolliert den Fehler-Publish."""
        self.fehler_aufrufe.append((calculation_id, detail, traceparent))


class FakeComputeHandler:
    """Benannter MockTransport-Handler: zeichnet Request-Header auf und antwortet lokal."""

    def __init__(self) -> None:
        """Initialisiert den Handler mit leerem Header-Protokoll."""
        self.headers: list[httpx.Headers] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Zeichnet die Header auf und liefert eine 200-Antwort ohne Netzwerk."""
        self.headers.append(request.headers)
        return httpx.Response(200, json={"result": "8.5"})


class FakeHttpxInstrumentor:
    """Benannte Instrumentor-Attrappe: protokolliert instrument-Aufrufe klassenweit.

    Die Implementierung erzeugt den Instrumentor ohne Argumente
    (``HTTPXClientInstrumentor()``); das Protokoll liegt deshalb auf der Klasse
    und wird je Test zurückgesetzt.
    """

    protokoll: ClassVar[list[dict[str, object]]] = []

    def instrument(self, **kwargs: object) -> None:
        """Protokolliert die Keyword-Argumente der Aktivierung."""
        FakeHttpxInstrumentor.protokoll.append(dict(kwargs))


def _baue_command(operator: Operator = "-") -> SubmitCalculationCommand:
    """Konstruiert einen validierten Auftrag mit fester UUID."""
    felder: dict[str, str] = {
        "calculation_id": UUID_BEISPIEL,
        "operand_a": "12.5",
        "operator": operator,
        "operand_b": "4",
    }
    # Bewusst untypisierte Übergabe: Das Modell validiert die Strings zur Laufzeit.
    return SubmitCalculationCommand(**cast("dict[str, Any]", felder))


def _metriken(reader: InMemoryMetricReader, name: str) -> list[Metric]:
    """Sammelt Metriken eines Namens; ohne Messdaten wird [] geliefert."""
    daten = reader.get_metrics_data()
    if daten is None:
        return []
    return [
        metrik
        for resource in daten.resource_metrics
        for scope in resource.scope_metrics
        for metrik in scope.metrics
        if metrik.name == name
    ]


def _datenpunkte(
    reader: InMemoryMetricReader, name: str
) -> list[NumberDataPoint | HistogramDataPoint]:
    """Sammelt Datenpunkte einer Metrik aus Summen und Histogrammen."""
    punkte: list[NumberDataPoint | HistogramDataPoint] = []
    for metrik in _metriken(reader, name):
        if isinstance(metrik.data, Sum | Histogram):
            punkte.extend(metrik.data.data_points)
    return punkte


async def test_instrumente_mit_injizierten_providern() -> None:
    """Counter und Histogramm tragen Namen, Units und Attribute des Vertrags."""
    exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    try:
        telemetry = create_backend_telemetry(
            BackendSettings(),
            tracer_provider=tracer_provider,
            meter_provider=meter_provider,
        )
        assert telemetry.tracer_provider is tracer_provider
        assert telemetry.meter_provider is meter_provider
        probe_span = telemetry.tracer.start_span("telemetrie-probe")
        probe_span.end()
        assert [span.name for span in exporter.get_finished_spans()] == ["telemetrie-probe"]
        telemetry.calculations_counter.add(1, {"operator": "+", "status": "ok"})
        telemetry.compute_duration.record(42.0, {"operator": "+"})
        zaehler_metriken = _metriken(reader, COUNTER_NAME)
        assert len(zaehler_metriken) == 1
        assert zaehler_metriken[0].unit == "1"
        zaehler_punkte = _datenpunkte(reader, COUNTER_NAME)
        assert len(zaehler_punkte) == 1
        zaehler = zaehler_punkte[0]
        assert isinstance(zaehler, NumberDataPoint)
        assert zaehler.attributes == {"operator": "+", "status": "ok"}
        assert zaehler.value == 1
        dauer_metriken = _metriken(reader, HISTOGRAMM_NAME)
        assert len(dauer_metriken) == 1
        assert dauer_metriken[0].unit == "ms"
        dauer_punkte = _datenpunkte(reader, HISTOGRAMM_NAME)
        assert len(dauer_punkte) == 1
        dauer = dauer_punkte[0]
        assert isinstance(dauer, HistogramDataPoint)
        assert dauer.attributes == {"operator": "+"}
        assert dauer.count == 1
        assert dauer.sum == 42.0
    finally:
        tracer_provider.shutdown()
        meter_provider.shutdown()


async def test_ohne_otlp_endpunkt_funktionieren_instrumente() -> None:
    """Ohne OTLP-Endpunkt entstehen eigene Provider mit funktionierenden Instrumenten."""
    telemetry = create_backend_telemetry(BackendSettings())
    try:
        assert isinstance(telemetry.tracer_provider, TracerProvider)
        assert isinstance(telemetry.meter_provider, MeterProvider)
        telemetry.calculations_counter.add(1, {"operator": "+", "status": "ok"})
        telemetry.compute_duration.record(1.0, {"operator": "+"})
        span = telemetry.tracer.start_span("ohne-export")
        assert span.is_recording()
        span.end()
    finally:
        telemetry.tracer_provider.shutdown()
        telemetry.meter_provider.shutdown()


def test_activate_httpx_instrumentierung_bindet_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """activate_httpx_instrumentierung aktiviert den Instrumentor mit dem TracerProvider."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    FakeHttpxInstrumentor.protokoll.clear()
    monkeypatch.setattr(backend_telemetrie, "HTTPXClientInstrumentor", FakeHttpxInstrumentor)
    try:
        activate_httpx_instrumentation(provider)
        assert FakeHttpxInstrumentor.protokoll == [{"tracer_provider": provider}]
    finally:
        provider.shutdown()


async def test_httpx_client_instrumentierung_propagiert_traceparent() -> None:
    """Ein instrumentierter Client sendet traceparent mit der Trace-ID des aktiven Spans.

    ``instrument_client`` wrappt die Transport-Instanz und erfasst dadurch auch
    ``httpx.MockTransport``; die globale ``instrument()``-Variante patcht nur
    ``AsyncHTTPTransport`` und wäre hier wirkungslos.
    """
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    handler = FakeComputeHandler()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://testserver")
    try:
        HTTPXClientInstrumentor.instrument_client(client, tracer_provider=provider)
        tracer = provider.get_tracer("task58-test")
        with tracer.start_as_current_span("eltern") as eltern:
            response = await client.get("/compute")
        assert response.status_code == 200
        assert len(handler.headers) == 1
        traceparent = handler.headers[0].get("traceparent")
        assert traceparent is not None
        erwartete_trace_id = format(eltern.get_span_context().trace_id, "032x")
        assert traceparent.split("-")[1] == erwartete_trace_id
    finally:
        HTTPXClientInstrumentor.uninstrument_client(client)
        await client.aclose()
        provider.shutdown()


async def test_worker_dispatch_span_und_fehlermetriken() -> None:
    """Worker-Fehler: calculator.dispatch ohne calculator.compute, status=error und Dauer."""
    exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    try:
        telemetry = create_backend_telemetry(
            BackendSettings(),
            tracer_provider=tracer_provider,
            meter_provider=meter_provider,
        )
        worker = CalculationWorker(
            repository=FakeRepository(),
            publisher=FakePublisher(),
            calc_client=FakeCalculationClient(
                fehler=CalculationUnavailableError(
                    "Keine Berechnung über calcops-Services möglich."
                )
            ),
            tracer=telemetry.tracer,
            calculations_counter=telemetry.calculations_counter,
            compute_duration=telemetry.compute_duration,
        )
        worker.schedule(_baue_command(operator="-"), "u1", "Alice")
        await worker.drain()
        namen = [span.name for span in exporter.get_finished_spans()]
        assert "calculator.dispatch" in namen
        assert "calculator.compute" not in namen
        zaehler_punkte = _datenpunkte(reader, COUNTER_NAME)
        assert len(zaehler_punkte) == 1
        zaehler = zaehler_punkte[0]
        assert isinstance(zaehler, NumberDataPoint)
        assert zaehler.attributes == {"operator": "-", "status": "error"}
        assert zaehler.value == 1
        dauer_punkte = _datenpunkte(reader, HISTOGRAMM_NAME)
        assert len(dauer_punkte) == 1
        dauer = dauer_punkte[0]
        assert isinstance(dauer, HistogramDataPoint)
        assert dauer.attributes == {"operator": "-"}
        assert dauer.count >= 1
    finally:
        tracer_provider.shutdown()
        meter_provider.shutdown()
