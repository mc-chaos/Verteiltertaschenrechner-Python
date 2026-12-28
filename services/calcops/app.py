#!/usr/bin/env python3
# Linting: ruff check services/calcops/app.py
# Testing: pytest tests/unit/test_calcops_api.py
# Frameworks: ruff, pytest

"""FastAPI-Anwendung für genau einen Berechnungs-Operator.

Ein calcops-Service stellt ``POST /compute`` für die eigentliche Berechnung
und ``GET /healthz`` als Liveness-Endpunkt bereit. Die Telemetrie folgt dem
OTel-Vertrag der Spezifikation.
"""

import json
import os
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal, cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Tracer

from services.calcops.config import SERVICE_NAMES, CalcopsSettings
from services.shared.decimal_math import (
    Operator,
    compute_result,
    format_decimal_fixed,
    parse_operand,
)

OPERAND_FEHLER = (
    "operand_a und operand_b müssen endliche Dezimalzahlen mit höchstens 10 "
    "Nachkommastellen im Bereich [-1e12, 1e12] sein."
)
FELDER_FEHLER = "Der Request-Body darf genau operand_a und operand_b enthalten."
DIVISION_FEHLER = "Division durch Null ist nicht erlaubt."
JSON_FEHLER = "Der Request-Body ist kein gültiges JSON."

_EXCLUDED_ASGI_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]


class _CalcError(Exception):
    """Ein Fehler mit HTTP-Status und einheitlicher Fehlerhülle."""

    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.code = code
        self.detail = detail

    def response(self) -> JSONResponse:
        """Baut die JSON-Fehlerantwort gemäß calcops-Vertrag."""
        return JSONResponse(
            content={"error": {"code": self.code, "detail": self.detail}},
            status_code=self.status_code,
        )


def _build_resource(service_name: str) -> Resource:
    """Baut eine OTel-Resource mit dem Dienstnamen."""
    return Resource.create({"service.name": service_name})


def _build_tracer_provider(service_name: str) -> TracerProvider:
    """Baut einen TracerProvider, nur mit OTLP-Exporter wenn konfiguriert."""
    provider = TracerProvider(resource=_build_resource(service_name))
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    return provider


def _build_meter_provider(service_name: str) -> MeterProvider:
    """Baut einen MeterProvider, nur mit OTLP-Exporter wenn konfiguriert."""
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        exporter = OTLPMetricExporter(endpoint=endpoint)
        reader = PeriodicExportingMetricReader(exporter)
        return MeterProvider(metric_readers=[reader], resource=_build_resource(service_name))
    return MeterProvider(resource=_build_resource(service_name))


def _span_attributes(operator: Operator) -> dict[str, str]:
    """Baut die Attribute des ``calculator.compute``-Spans."""
    return {
        "calculation.operator": operator,
        "calculation.service": SERVICE_NAMES[operator],
    }


def _elapsed_milliseconds(started: float) -> float:
    """Liefert die seit ``started`` vergangene Zeit in Millisekunden."""
    return (time.perf_counter() - started) * 1000


async def _read_operands(request: Request) -> tuple[object, object]:
    """Parst den Request-Body und prüft, dass er genau zwei Felder hat.

    Args:
        request: Der eingehende FastAPI-Request.

    Returns:
        Die beiden rohen Operandenwerte.

    Raises:
        _CalcError: Bei nicht wohlgeformtem JSON (400) oder falschen Feldern
            (422).
    """
    try:
        payload: object = json.loads(await request.body())
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise _CalcError(400, "INVALID_INPUT", JSON_FEHLER) from exc
    if not isinstance(payload, dict):
        raise _CalcError(422, "INVALID_INPUT", FELDER_FEHLER)
    body = cast(dict[str, object], payload)
    if set(body) != {"operand_a", "operand_b"}:
        raise _CalcError(422, "INVALID_INPUT", FELDER_FEHLER)
    return body["operand_a"], body["operand_b"]


def _compute_operands(operator: Operator, operand_a: object, operand_b: object) -> str:
    """Validiert und berechnet die beiden Operanden.

    Args:
        operator: Der im Prozess festgelegte Operator.
        operand_a: Erster roher Operand.
        operand_b: Zweiter roher Operand.

    Returns:
        Der fertig formatierte Ergebnis-String.

    Raises:
        _CalcError: Bei ungültigen Operanden (422 ``INVALID_INPUT``) oder
            Division durch null (422 ``DIVISION_BY_ZERO``).
    """
    try:
        a = parse_operand(operand_a)
        b = parse_operand(operand_b)
    except ValueError as exc:
        raise _CalcError(422, "INVALID_INPUT", OPERAND_FEHLER) from exc
    try:
        result = compute_result(a, operator, b)
    except ValueError as exc:
        raise _CalcError(422, "DIVISION_BY_ZERO", DIVISION_FEHLER) from exc
    return format_decimal_fixed(result)


async def _handle_compute(
    request: Request,
    operator: Operator,
    tracer: Tracer,
    counter: Counter,
    duration: Histogram,
) -> JSONResponse:
    """Behandelt einen ``POST /compute``-Request samt Telemetrie."""
    started = time.perf_counter()
    with tracer.start_as_current_span("calculator.compute", attributes=_span_attributes(operator)):
        try:
            operand_a, operand_b = await _read_operands(request)
            result = _compute_operands(operator, operand_a, operand_b)
            response = JSONResponse({"result": result})
            status = "ok"
        except _CalcError as error:
            response = error.response()
            status = "error"
    counter.add(1, {"operator": operator, "status": status})
    duration.record(_elapsed_milliseconds(started))
    return response


def create_calcops_app(
    settings: CalcopsSettings | None = None,
    *,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
) -> FastAPI:
    """Baut die FastAPI-App für genau einen calcops-Operator.

    Args:
        settings: Die Prozesskonfiguration. Ohne Angabe wird sie über
            ``CalcopsSettings.from_env()`` aus der Umgebung gelesen.
        tracer_provider: Ein injizierbarer ``TracerProvider`` für Tests von
            Spans; ohne Angabe wird ein eigener SDK-Provider aufgebaut.
        meter_provider: Ein injizierbarer ``MeterProvider`` für Tests von
            Metriken; ohne Angabe wird ein eigener SDK-Provider aufgebaut.

    Returns:
        Die konfigurierte ``FastAPI``-Anwendung.
    """
    resolved_settings = settings or CalcopsSettings.from_env()
    own_tracer = tracer_provider is None
    own_meter = meter_provider is None
    effective_tracer = tracer_provider or _build_tracer_provider(resolved_settings.service_name)
    effective_meter = meter_provider or _build_meter_provider(resolved_settings.service_name)

    @asynccontextmanager
    async def _lifespan(_: FastAPI) -> AsyncGenerator[None]:
        yield
        if own_tracer:
            effective_tracer.shutdown()
        if own_meter:
            effective_meter.shutdown()

    app = FastAPI(lifespan=_lifespan)

    tracer = effective_tracer.get_tracer("calculator.calcops")
    meter = effective_meter.get_meter("calculator.calcops")
    counter = meter.create_counter("calculator.calcops.computations")
    duration = meter.create_histogram("calculator.calcops.compute.duration", unit="ms")

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=effective_tracer,
        meter_provider=effective_meter,
        excluded_urls="/healthz",
        exclude_spans=_EXCLUDED_ASGI_SPANS,
    )

    @app.post("/compute")
    async def _compute(request: Request) -> JSONResponse:
        return await _handle_compute(request, resolved_settings.operator, tracer, counter, duration)

    @app.get("/healthz")
    async def _healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
