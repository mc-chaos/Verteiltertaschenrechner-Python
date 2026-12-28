#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_calcops_api.py
# Testing: pytest tests/unit/test_calcops_api.py
# Frameworks: ruff, pytest

"""Unit-Tests für die calcops-API (TASK-54): Vertrag, Fehlerhüllen, Konfiguration und OTel."""

import dataclasses
from typing import Final

import httpx
import pytest
from fastapi import FastAPI
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    Histogram,
    HistogramDataPoint,
    InMemoryMetricReader,
    Metric,
    NumberDataPoint,
    Sum,
)
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from services.calcops.app import create_calcops_app
from services.calcops.config import CalcopsSettings
from services.shared.decimal_math import Operator

OPERATOR_FEHLER: Final = "CALC_OPERATOR muss genau einer der Werte +, -, * oder / sein."
OPERAND_FEHLER: Final = (
    "operand_a und operand_b müssen endliche Dezimalzahlen mit höchstens 10 "
    "Nachkommastellen im Bereich [-1e12, 1e12] sein."
)
FELDER_FEHLER: Final = "Der Request-Body darf genau operand_a und operand_b enthalten."
DIVISION_FEHLER: Final = "Division durch Null ist nicht erlaubt."
JSON_FEHLER: Final = "Der Request-Body ist kein gültiges JSON."
TRACEPARENT: Final = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
ERWARTETE_TRACE_ID: Final = int("4bf92f3577b34da6a3ce929d0e0e4736", 16)


def _make_settings(monkeypatch: pytest.MonkeyPatch, operator: Operator) -> CalcopsSettings:
    """Baut die Konfiguration aus einer kontrollierten Umgebung."""
    monkeypatch.setenv("CALC_OPERATOR", operator)
    monkeypatch.delenv("CALC_PORT", raising=False)
    monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    return CalcopsSettings.from_env()


def _client(app: FastAPI) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Testclient für die calcops-App."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def _compute(client: httpx.AsyncClient, operand_a: str, operand_b: str) -> httpx.Response:
    """Schickt einen Compute-Request mit zwei Operanden-Strings."""
    return await client.post("/compute", json={"operand_a": operand_a, "operand_b": operand_b})


def _assert_error(response: httpx.Response, status: int, code: str, detail: str) -> None:
    """Prüft den HTTP-Status und die exakte Fehlerhülle."""
    assert response.status_code == status
    body: object = response.json()
    assert body == {"error": {"code": code, "detail": detail}}


def _tracer_provider(exporter: InMemorySpanExporter) -> TracerProvider:
    """Baut einen TracerProvider mit In-Memory-Export."""
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider


def _spans_mit_namen(exporter: InMemorySpanExporter, name: str) -> list[ReadableSpan]:
    """Sammelt exportierte Spans mit dem gegebenen Namen."""
    return [span for span in exporter.get_finished_spans() if span.name == name]


def _server_spans(exporter: InMemorySpanExporter) -> list[ReadableSpan]:
    """Sammelt exportierte Server-Spans."""
    return [span for span in exporter.get_finished_spans() if span.kind == SpanKind.SERVER]


def _metrics(reader: InMemoryMetricReader, name: str) -> list[Metric]:
    """Sammelt Metriken eines Namens; ohne Messdaten wird [] geliefert."""
    metrics_data = reader.get_metrics_data()
    if metrics_data is None:
        return []
    return [
        metric
        for resource in metrics_data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
        if metric.name == name
    ]


def _metric_points(
    reader: InMemoryMetricReader, name: str
) -> list[NumberDataPoint | HistogramDataPoint]:
    """Sammelt Datenpunkte einer Metrik aus Summen und Histogrammen."""
    points: list[NumberDataPoint | HistogramDataPoint] = []
    for metric in _metrics(reader, name):
        if isinstance(metric.data, Sum | Histogram):
            points.extend(metric.data.data_points)
    return points


def _cleanup(app: FastAPI | None, provider: TracerProvider | MeterProvider) -> None:
    """Entfernt die Instrumentierung und fährt den Provider herunter."""
    if app is not None:
        FastAPIInstrumentor.uninstrument_app(app)
    provider.shutdown()


@pytest.mark.parametrize(
    ("operator", "operand_a", "operand_b", "expected"),
    [
        ("+", "12.5", "4", "16.5"),
        ("-", "12.5", "4", "8.5"),
        ("*", "12.5", "4", "50"),
        ("/", "12.5", "4", "3.125"),
        ("+", "0.1", "0.2", "0.3"),
        ("+", "1.50", "1.50", "3"),
        ("*", "0.0000000001", "1", "0.0000000001"),
        ("+", "1000000000000", "0", "1000000000000"),
        ("/", "1", "3", "0.3333333333"),
    ],
)
async def test_compute_erfolg_je_operator(
    monkeypatch: pytest.MonkeyPatch,
    operator: Operator,
    operand_a: str,
    operand_b: str,
    expected: str,
) -> None:
    """POST /compute liefert 200 mit exakt formatiertem Ergebnis."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, operator))
    async with _client(app) as client:
        response = await _compute(client, operand_a, operand_b)
    assert response.status_code == 200
    body: object = response.json()
    assert body == {"result": expected}


@pytest.mark.parametrize(
    "operand_a",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        12.5,
        5,
        True,
        "0.12345678901",
        "1000000000000.1",
        "-1000000000000.1",
        "abc",
        "",
        None,
        ["1"],
    ],
)
async def test_compute_ungueltiger_operand_a(
    monkeypatch: pytest.MonkeyPatch, operand_a: object
) -> None:
    """Ungültige operand_a-Werte liefern 422 mit exakter Fehlerhülle."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "+"))
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": operand_a, "operand_b": "1"})
    _assert_error(response, 422, "INVALID_INPUT", OPERAND_FEHLER)


async def test_compute_ungueltiger_operand_b(monkeypatch: pytest.MonkeyPatch) -> None:
    """Auch operand_b wird validiert (NaN als Beispiel)."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "+"))
    async with _client(app) as client:
        response = await _compute(client, "1", "NaN")
    _assert_error(response, 422, "INVALID_INPUT", OPERAND_FEHLER)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"operand_a": "1"},
        {"operand_b": "1"},
        {"operand_a": "1", "operand_b": "2", "operator": "+"},
        {"operand_a": "1", "operand_b": "2", "foo": "x"},
    ],
)
async def test_compute_fehlende_oder_unbekannte_felder(
    monkeypatch: pytest.MonkeyPatch, body: dict[str, str]
) -> None:
    """Der Body darf genau operand_a und operand_b enthalten."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "+"))
    async with _client(app) as client:
        response = await client.post("/compute", json=body)
    _assert_error(response, 422, "INVALID_INPUT", FELDER_FEHLER)


@pytest.mark.parametrize("operand_b", ["0", "0.00", "-0"])
async def test_division_durch_null(monkeypatch: pytest.MonkeyPatch, operand_b: str) -> None:
    """Der Divisions-Service lehnt operand_b == 0 mit 422 ab."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "/"))
    async with _client(app) as client:
        response = await _compute(client, "5", operand_b)
    _assert_error(response, 422, "DIVISION_BY_ZERO", DIVISION_FEHLER)


@pytest.mark.parametrize(("operator", "expected"), [("+", "5"), ("-", "5"), ("*", "0")])
async def test_null_bei_anderen_operatoren_erlaubt(
    monkeypatch: pytest.MonkeyPatch, operator: Operator, expected: str
) -> None:
    """Null ist nur bei Division als zweiter Operand verboten."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, operator))
    async with _client(app) as client:
        response = await _compute(client, "5", "0")
    assert response.status_code == 200
    body: object = response.json()
    assert body == {"result": expected}


@pytest.mark.parametrize("raw", [b'{"operand_a": "1",', b"kein json"])
async def test_compute_ungueltiges_json(monkeypatch: pytest.MonkeyPatch, raw: bytes) -> None:
    """Nicht wohlgeformtes JSON liefert 400 mit exakter Fehlerhülle."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "+"))
    async with _client(app) as client:
        response = await client.post(
            "/compute", content=raw, headers={"content-type": "application/json"}
        )
    _assert_error(response, 400, "INVALID_INPUT", JSON_FEHLER)


async def test_unbekannter_pfad_liefert_404(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein unbekannter Pfad liefert 404."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "+"))
    async with _client(app) as client:
        response = await client.get("/unbekannt")
    assert response.status_code == 404


async def test_falsche_methode_liefert_405(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /compute und POST /healthz liefern 405."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "+"))
    async with _client(app) as client:
        get_compute = await client.get("/compute")
        post_healthz = await client.post("/healthz")
    assert get_compute.status_code == 405
    assert post_healthz.status_code == 405


async def test_healthz_liefert_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /healthz liefert 200 mit exakt {"status": "ok"}."""
    app = create_calcops_app(settings=_make_settings(monkeypatch, "+"))
    async with _client(app) as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    body: object = response.json()
    assert body == {"status": "ok"}


def test_from_env_ohne_operator(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne CALC_OPERATOR bricht die Konfiguration mit exakter Meldung ab."""
    monkeypatch.delenv("CALC_OPERATOR", raising=False)
    with pytest.raises(ValueError) as excinfo:
        CalcopsSettings.from_env()
    assert str(excinfo.value) == OPERATOR_FEHLER


@pytest.mark.parametrize("operator", ["%", "add", "", "++", " "])
def test_from_env_ungueltiger_operator(monkeypatch: pytest.MonkeyPatch, operator: str) -> None:
    """Ungültige Operatoren werden mit exakter Meldung abgelehnt."""
    monkeypatch.setenv("CALC_OPERATOR", operator)
    with pytest.raises(ValueError) as excinfo:
        CalcopsSettings.from_env()
    assert str(excinfo.value) == OPERATOR_FEHLER


@pytest.mark.parametrize(
    ("operator", "service_name"),
    [
        ("+", "calculator-add"),
        ("-", "calculator-sub"),
        ("*", "calculator-mul"),
        ("/", "calculator-div"),
    ],
)
def test_from_env_defaults(
    monkeypatch: pytest.MonkeyPatch, operator: Operator, service_name: str
) -> None:
    """Standard-Port 8002 und Service-Name je Operator."""
    settings = _make_settings(monkeypatch, operator)
    assert settings.operator == operator
    assert settings.port == 8002
    assert settings.service_name == service_name


def test_from_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """CALC_PORT und OTEL_SERVICE_NAME überschreiben die Defaults."""
    monkeypatch.setenv("CALC_OPERATOR", "+")
    monkeypatch.setenv("CALC_PORT", "9100")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "custom-calc")
    settings = CalcopsSettings.from_env()
    assert settings.port == 9100
    assert settings.service_name == "custom-calc"


def test_settings_sind_frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    """CalcopsSettings ist eine unveränderliche Dataclass."""
    settings = _make_settings(monkeypatch, "+")
    assert dataclasses.is_dataclass(settings)
    with pytest.raises(dataclasses.FrozenInstanceError):
        # Direkte Zuweisung an frozen-Felder ist ein Pyright-Fehler; setattr ist Absicht.
        setattr(settings, "port", 9100)  # noqa: B010


def test_create_app_ohne_operator(monkeypatch: pytest.MonkeyPatch) -> None:
    """create_calcops_app() bricht ohne CALC_OPERATOR mit exakter Meldung ab."""
    monkeypatch.delenv("CALC_OPERATOR", raising=False)
    with pytest.raises(ValueError) as excinfo:
        create_calcops_app()
    assert str(excinfo.value) == OPERATOR_FEHLER


@pytest.mark.parametrize(
    ("operator", "service"),
    [("+", "calc-add"), ("-", "calc-sub"), ("*", "calc-mul"), ("/", "calc-div")],
)
async def test_compute_span_attribute(
    monkeypatch: pytest.MonkeyPatch, operator: Operator, service: str
) -> None:
    """Span calculator.compute trägt Operator- und Service-Attribut."""
    exporter = InMemorySpanExporter()
    provider = _tracer_provider(exporter)
    app: FastAPI | None = None
    try:
        app = create_calcops_app(
            settings=_make_settings(monkeypatch, operator), tracer_provider=provider
        )
        async with _client(app) as client:
            response = await _compute(client, "7", "5")
        assert response.status_code == 200
        spans = _spans_mit_namen(exporter, "calculator.compute")
        assert len(spans) == 1
        attributes = spans[0].attributes
        assert attributes["calculation.operator"] == operator
        assert attributes["calculation.service"] == service
    finally:
        _cleanup(app, provider)


async def test_healthz_ohne_server_span(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /healthz erzeugt keinen Server-Span."""
    exporter = InMemorySpanExporter()
    provider = _tracer_provider(exporter)
    app: FastAPI | None = None
    try:
        app = create_calcops_app(
            settings=_make_settings(monkeypatch, "+"), tracer_provider=provider
        )
        async with _client(app) as client:
            response = await client.get("/healthz")
        assert response.status_code == 200
        assert _server_spans(exporter) == []
    finally:
        _cleanup(app, provider)


async def test_compute_mit_server_span(monkeypatch: pytest.MonkeyPatch) -> None:
    """POST /compute erzeugt einen Server-Span."""
    exporter = InMemorySpanExporter()
    provider = _tracer_provider(exporter)
    app: FastAPI | None = None
    try:
        app = create_calcops_app(
            settings=_make_settings(monkeypatch, "+"), tracer_provider=provider
        )
        async with _client(app) as client:
            response = await _compute(client, "7", "5")
        assert response.status_code == 200
        server_spans = _server_spans(exporter)
        assert len(server_spans) == 1
        assert "POST /compute" in server_spans[0].name
    finally:
        _cleanup(app, provider)


async def test_traceparent_wird_uebernommen(monkeypatch: pytest.MonkeyPatch) -> None:
    """Der W3C-traceparent-Header setzt die Trace-ID des Compute-Spans."""
    exporter = InMemorySpanExporter()
    provider = _tracer_provider(exporter)
    app: FastAPI | None = None
    try:
        app = create_calcops_app(
            settings=_make_settings(monkeypatch, "+"), tracer_provider=provider
        )
        async with _client(app) as client:
            response = await client.post(
                "/compute",
                json={"operand_a": "7", "operand_b": "5"},
                headers={"traceparent": TRACEPARENT},
            )
        assert response.status_code == 200
        spans = _spans_mit_namen(exporter, "calculator.compute")
        assert len(spans) == 1
        context = spans[0].context
        assert context is not None
        assert context.trace_id == ERWARTETE_TRACE_ID
    finally:
        _cleanup(app, provider)


async def test_counter_nach_erfolg(monkeypatch: pytest.MonkeyPatch) -> None:
    """Counter calculator.calcops.computations zählt Erfolge mit status=ok."""
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    app: FastAPI | None = None
    try:
        app = create_calcops_app(settings=_make_settings(monkeypatch, "+"), meter_provider=provider)
        async with _client(app) as client:
            response = await _compute(client, "7", "5")
        assert response.status_code == 200
        points = _metric_points(reader, "calculator.calcops.computations")
        assert len(points) == 1
        point = points[0]
        assert isinstance(point, NumberDataPoint)
        assert point.attributes == {"operator": "+", "status": "ok"}
        assert point.value == 1
    finally:
        _cleanup(app, provider)


async def test_counter_nach_fehler(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ungültige Operanden zählen mit status=error."""
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    app: FastAPI | None = None
    try:
        app = create_calcops_app(settings=_make_settings(monkeypatch, "+"), meter_provider=provider)
        async with _client(app) as client:
            response = await _compute(client, "NaN", "5")
        _assert_error(response, 422, "INVALID_INPUT", OPERAND_FEHLER)
        points = _metric_points(reader, "calculator.calcops.computations")
        assert len(points) == 1
        point = points[0]
        assert isinstance(point, NumberDataPoint)
        assert point.attributes == {"operator": "+", "status": "error"}
        assert point.value == 1
    finally:
        _cleanup(app, provider)


async def test_duration_histogramm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Histogramm calculator.calcops.compute.duration steht in ms mit Datenpunkten."""
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    app: FastAPI | None = None
    try:
        app = create_calcops_app(settings=_make_settings(monkeypatch, "+"), meter_provider=provider)
        async with _client(app) as client:
            response = await _compute(client, "7", "5")
        assert response.status_code == 200
        metrics = _metrics(reader, "calculator.calcops.compute.duration")
        assert len(metrics) == 1
        metric = metrics[0]
        assert metric.unit == "ms"
        assert isinstance(metric.data, Histogram)
        assert len(metric.data.data_points) > 0
    finally:
        _cleanup(app, provider)
