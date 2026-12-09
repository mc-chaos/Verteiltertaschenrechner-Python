#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_calcops_api.py
# Testing: pytest tests/unit/test_calcops_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für die calcops-Microservices: HTTP-Vertrag, Konfiguration und OTel.

Die Tests erzeugen die App über ``create_calcops_app`` mit injizierten
SDK-Providern und prüfen sie über ``httpx``-ASGI-Transport. Es werden weder
Netzwerk, Datenbank noch Collector benötigt. Alle Fehlertexte werden wörtlich
gegen die Spezifikation ``2026-12-09-calcops-design.md`` geprüft.
"""

import dataclasses
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from services.calcops.app import create_calcops_app
from services.calcops.config import CalcopsSettings
from services.shared.decimal_math import parse_operand

_INVALID_OPERAND_DETAIL = (
    "operand_a und operand_b müssen endliche Dezimalzahlen mit höchstens 10 "
    "Nachkommastellen im Bereich [-1e12, 1e12] sein."
)
_FIELDS_DETAIL = "Der Request-Body darf genau operand_a und operand_b enthalten."
_DIVISION_BY_ZERO_DETAIL = "Division durch Null ist nicht erlaubt."
_BAD_JSON_DETAIL = "Der Request-Body ist kein gültiges JSON."
_OPERATOR_ENV_ERROR = "CALC_OPERATOR muss genau einer der Werte +, -, * oder / sein."

_SERVICE_NAMES = {"+": "calc-add", "-": "calc-sub", "*": "calc-mul", "/": "calc-div"}


def _settings_from_env(monkeypatch: pytest.MonkeyPatch, operator: str) -> CalcopsSettings:
    """Erzeugt Einstellungen mit Default-Werten und festem Operator aus der Umgebung."""
    monkeypatch.setenv("CALC_OPERATOR", operator)
    monkeypatch.delenv("CALC_PORT", raising=False)
    monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    return CalcopsSettings.from_env()


def _make_app(
    monkeypatch: pytest.MonkeyPatch,
    operator: str,
    *,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
) -> FastAPI:
    """Baut eine calcops-App mit isoliertem TracerProvider für den Operator."""
    return create_calcops_app(
        settings=_settings_from_env(monkeypatch, operator),
        tracer_provider=tracer_provider if tracer_provider is not None else TracerProvider(),
        meter_provider=meter_provider,
    )


def _client(app: FastAPI) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client ohne echten Netzwerk-Socket."""
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def _assert_error(response: httpx.Response, status: int, code: str, detail: str) -> None:
    """Prüft Status und die exakte Fehlerhülle ohne zusätzliche interne Felder."""
    assert response.status_code == status
    assert response.json() == {"error": {"code": code, "detail": detail}}


def _metrics(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """Sammelt alle Metrik-Objekte eines Namens aus einem In-Memory-Reader."""
    found: list[Any] = []
    data = reader.get_metrics_data()
    if data is None:
        return found
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    found.append(metric)
    return found


def _metric_points(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """Sammelt alle Datenpunkte einer Metrik aus einem In-Memory-Reader."""
    points: list[Any] = []
    for metric in _metrics(reader, name):
        points.extend(metric.data.data_points)
    return points


# ---------------------------------------------------------------------------
# POST /compute: Erfolg und Formatierung
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("operator", "operand_a", "operand_b", "expected"),
    [
        ("+", "12.5", "4", "16.5"),
        ("-", "12.5", "4", "8.5"),
        ("*", "12.5", "4", "50"),
        ("/", "12.5", "4", "3.125"),
    ],
)
async def test_compute_success_per_operator(
    monkeypatch: pytest.MonkeyPatch,
    operator: str,
    operand_a: str,
    operand_b: str,
    expected: str,
) -> None:
    """Jeder Operator liefert 200 mit exakt formatiertem Ergebnis-String."""
    app = _make_app(monkeypatch, operator)
    async with _client(app) as client:
        response = await client.post(
            "/compute", json={"operand_a": operand_a, "operand_b": operand_b}
        )

    assert response.status_code == 200
    assert response.json() == {"result": expected}


async def test_compute_formats_point_one_plus_point_two_exactly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``0.1 + 0.2`` ergibt exakt ``"0.3"`` ohne Gleitkomma-Artefakte."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "0.1", "operand_b": "0.2"})

    assert response.status_code == 200
    assert response.json() == {"result": "0.3"}


async def test_compute_strips_trailing_fraction_zeros(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein Ergebnis mit Nachkomma-Nullen wird ohne diese ausgegeben."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "1.50", "operand_b": "1.50"})

    assert response.status_code == 200
    assert response.json() == {"result": "3"}


async def test_compute_small_result_without_exponent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sehr kleine Ergebnisse erscheinen in Festkommaschreibweise ohne Exponent."""
    app = _make_app(monkeypatch, "*")
    async with _client(app) as client:
        response = await client.post(
            "/compute", json={"operand_a": "0.0000000001", "operand_b": "1"}
        )

    assert response.status_code == 200
    assert response.json() == {"result": "0.0000000001"}


async def test_compute_accepts_boundary_magnitude(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exakt 1e12 bleibt als Randwert zulässig."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post(
            "/compute", json={"operand_a": "1000000000000", "operand_b": "0"}
        )

    assert response.status_code == 200
    assert response.json() == {"result": "1000000000000"}


# ---------------------------------------------------------------------------
# POST /compute: Eingabevalidierung
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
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
    ],
)
async def test_compute_rejects_invalid_operand_a(
    monkeypatch: pytest.MonkeyPatch, value: object
) -> None:
    """Ungültige Operanden liefern 422 mit Code und exaktem deutschen Text."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": value, "operand_b": "1"})

    _assert_error(response, 422, "INVALID_INPUT", _INVALID_OPERAND_DETAIL)


async def test_compute_rejects_invalid_operand_b(monkeypatch: pytest.MonkeyPatch) -> None:
    """Auch der zweite Operand wird validiert."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "1", "operand_b": "NaN"})

    _assert_error(response, 422, "INVALID_INPUT", _INVALID_OPERAND_DETAIL)


@pytest.mark.parametrize(
    "body",
    [{}, {"operand_a": "1"}, {"operand_b": "1"}],
)
async def test_compute_rejects_missing_fields(
    monkeypatch: pytest.MonkeyPatch, body: dict[str, str]
) -> None:
    """Fehlende Felder liefern 422 mit dem exakten Feld-Text."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json=body)

    _assert_error(response, 422, "INVALID_INPUT", _FIELDS_DETAIL)


@pytest.mark.parametrize("extra_field", ["operator", "foo"])
async def test_compute_rejects_unknown_fields(
    monkeypatch: pytest.MonkeyPatch, extra_field: str
) -> None:
    """Unbekannte Zusatzfelder liefern 422 mit dem exakten Feld-Text."""
    app = _make_app(monkeypatch, "+")
    body = {"operand_a": "1", "operand_b": "2", extra_field: "x"}
    async with _client(app) as client:
        response = await client.post("/compute", json=body)

    _assert_error(response, 422, "INVALID_INPUT", _FIELDS_DETAIL)


@pytest.mark.parametrize("zero", ["0", "0.00", "-0"])
async def test_division_by_zero_rejected_by_div_service(
    monkeypatch: pytest.MonkeyPatch, zero: str
) -> None:
    """Nur der Divisions-Service lehnt ``operand_b == 0`` mit 422 ab."""
    app = _make_app(monkeypatch, "/")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "1", "operand_b": zero})

    _assert_error(response, 422, "DIVISION_BY_ZERO", _DIVISION_BY_ZERO_DETAIL)


@pytest.mark.parametrize(
    ("operator", "expected"),
    [("+", "5"), ("-", "5"), ("*", "0")],
)
async def test_zero_operand_b_allowed_for_other_operators(
    monkeypatch: pytest.MonkeyPatch, operator: str, expected: str
) -> None:
    """Bei Addition, Subtraktion und Multiplikation ist ``0`` als Operand erlaubt."""
    app = _make_app(monkeypatch, operator)
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "5", "operand_b": "0"})

    assert response.status_code == 200
    assert response.json() == {"result": expected}


@pytest.mark.parametrize("raw_body", [b'{"operand_a": "1",', b"kein json"])
async def test_malformed_json_returns_400(monkeypatch: pytest.MonkeyPatch, raw_body: bytes) -> None:
    """Nicht wohlgeformtes JSON liefert 400 mit dem exakten deutschen Text."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post(
            "/compute", content=raw_body, headers={"content-type": "application/json"}
        )

    _assert_error(response, 400, "INVALID_INPUT", _BAD_JSON_DETAIL)


async def test_unknown_path_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein unbekannter Pfad liefert 404."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.get("/unbekannt")

    assert response.status_code == 404


async def test_get_compute_returns_405(monkeypatch: pytest.MonkeyPatch) -> None:
    """``GET /compute`` ist nicht erlaubt und liefert 405."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.get("/compute")

    assert response.status_code == 405


async def test_healthz_returns_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    """``GET /healthz`` liefert 200 mit exakt ``{"status": "ok"}``."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# Konfiguration
# ---------------------------------------------------------------------------


def test_from_env_requires_calc_operator(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne ``CALC_OPERATOR`` bricht ``from_env`` mit der exakten Meldung ab."""
    monkeypatch.delenv("CALC_OPERATOR", raising=False)
    with pytest.raises(ValueError) as excinfo:
        CalcopsSettings.from_env()
    assert str(excinfo.value) == _OPERATOR_ENV_ERROR


@pytest.mark.parametrize("value", ["%", "add", "", "++", " "])
def test_from_env_rejects_invalid_operator(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """Ein ungültiger ``CALC_OPERATOR`` wirft ValueError mit der exakten Meldung."""
    monkeypatch.setenv("CALC_OPERATOR", value)
    with pytest.raises(ValueError) as excinfo:
        CalcopsSettings.from_env()
    assert str(excinfo.value) == _OPERATOR_ENV_ERROR


@pytest.mark.parametrize(
    ("operator", "service_name"),
    [
        ("+", "calculator-add"),
        ("-", "calculator-sub"),
        ("*", "calculator-mul"),
        ("/", "calculator-div"),
    ],
)
def test_from_env_defaults_port_and_service_name(
    monkeypatch: pytest.MonkeyPatch, operator: str, service_name: str
) -> None:
    """Default-Port ist 8002; der Service-Name passt zum Operator."""
    settings = _settings_from_env(monkeypatch, operator)
    assert settings.port == 8002
    assert settings.service_name == service_name


def test_from_env_honors_explicit_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Explizite Werte für Port und Service-Name werden übernommen."""
    monkeypatch.setenv("CALC_OPERATOR", "+")
    monkeypatch.setenv("CALC_PORT", "9100")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "custom-calc")
    settings = CalcopsSettings.from_env()
    assert settings.port == 9100
    assert settings.service_name == "custom-calc"


def test_settings_is_frozen_dataclass(monkeypatch: pytest.MonkeyPatch) -> None:
    """``CalcopsSettings`` ist ein unveränderliches Dataclass."""
    settings = _settings_from_env(monkeypatch, "+")
    assert dataclasses.is_dataclass(settings)
    # Attributzuweisung dispatcht zur __setattr__ der Klasse; der explizite
    # Aufruf belegt das Frozen-Verhalten, ohne statisch ein Read-only-Feld
    # zuzuweisen. Das Objekt ist frisch für diesen Test erzeugt.
    with pytest.raises(dataclasses.FrozenInstanceError):
        CalcopsSettings.__setattr__(settings, "port", 9999)


# ---------------------------------------------------------------------------
# OpenTelemetry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("operator", ["+", "-", "*", "/"])
async def test_compute_span_has_operator_and_service_attributes(
    monkeypatch: pytest.MonkeyPatch, operator: str
) -> None:
    """Der Span ``calculator.compute`` trägt Operator und Container-Namen."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    app = _make_app(monkeypatch, operator, tracer_provider=provider)
    try:
        async with _client(app) as client:
            response = await client.post("/compute", json={"operand_a": "12.5", "operand_b": "4"})
        compute_spans = [
            span for span in exporter.get_finished_spans() if span.name == "calculator.compute"
        ]
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        provider.shutdown()

    assert response.status_code == 200
    assert len(compute_spans) == 1
    attributes = compute_spans[0].attributes
    assert attributes is not None
    assert attributes["calculation.operator"] == operator
    assert attributes["calculation.service"] == _SERVICE_NAMES[operator]


async def test_compute_records_ok_counter_and_duration_histogram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Erfolg zählt ``status=ok`` und erzeugt das Dauer-Histogramm in ms."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    app = _make_app(monkeypatch, "+", meter_provider=meter_provider)
    try:
        async with _client(app) as client:
            response = await client.post("/compute", json={"operand_a": "12.5", "operand_b": "4"})
        counter_points = _metric_points(reader, "calculator.calcops.computations")
        histograms = _metrics(reader, "calculator.calcops.compute.duration")
        histogram_points = _metric_points(reader, "calculator.calcops.compute.duration")
    finally:
        meter_provider.shutdown()

    assert response.status_code == 200
    assert any(
        point.attributes == {"operator": "+", "status": "ok"} and point.value == 1
        for point in counter_points
    )
    assert histograms
    assert histograms[0].unit == "ms"
    assert histogram_points


async def test_invalid_input_records_error_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein ungültiger Operand zählt als ``status=error``."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    app = _make_app(monkeypatch, "+", meter_provider=meter_provider)
    try:
        async with _client(app) as client:
            response = await client.post("/compute", json={"operand_a": "NaN", "operand_b": "1"})
        counter_points = _metric_points(reader, "calculator.calcops.computations")
    finally:
        meter_provider.shutdown()

    assert response.status_code == 422
    assert any(
        point.attributes == {"operator": "+", "status": "error"} and point.value == 1
        for point in counter_points
    )


async def test_healthz_creates_no_server_span(monkeypatch: pytest.MonkeyPatch) -> None:
    """``/healthz`` erzeugt keinen Server-Span, ``/compute`` schon."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    app = _make_app(monkeypatch, "+", tracer_provider=provider)
    try:
        async with _client(app) as client:
            health_response = await client.get("/healthz")
            compute_response = await client.post(
                "/compute", json={"operand_a": "1", "operand_b": "2"}
            )
        server_span_names = [
            span.name for span in exporter.get_finished_spans() if span.kind == SpanKind.SERVER
        ]
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        provider.shutdown()

    assert health_response.status_code == 200
    assert compute_response.status_code == 200
    assert "POST /compute" in server_span_names
    assert not any("healthz" in name for name in server_span_names)


# ---------------------------------------------------------------------------
# parse_operand
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12.5", Decimal("12.5")),
        ("-3", Decimal("-3")),
        ("0", Decimal("0")),
        ("0.0000000001", Decimal("0.0000000001")),
        ("1.1234567890", Decimal("1.1234567890")),
        ("1000000000000", Decimal("1000000000000")),
        ("-1000000000000", Decimal("-1000000000000")),
    ],
)
def test_parse_operand_valid_values(value: str, expected: Decimal) -> None:
    """Gültige Festkomma-Strings werden als Decimal zurückgegeben."""
    assert parse_operand(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "sNaN",
        "0.12345678901",
        "1000000000000.1",
        "-1000000000001",
        "abc",
        "",
        5,
        12.5,
        True,
        None,
        Decimal("1"),
        ["1"],
    ],
)
def test_parse_operand_rejects_invalid_values(value: object) -> None:
    """Nicht-Strings, nicht-endliche und zu große oder zu präzise Werte werfen ValueError."""
    with pytest.raises(ValueError):
        parse_operand(value)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
