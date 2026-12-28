#!/usr/bin/env python3
# Linting: ruff check services/backend/telemetry.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, opentelemetry

"""OpenTelemetry-Setup und -Vertrag des Backends.

Das Modul definiert die Spann-, Metrik- und Servicenamen des Backends sowie
den Aufbau der SDK-Provider. Der Span ``calculator.dispatch`` begleitet jede
Weiterleitung; die Metriken ``calculator.backend.calculations`` und
``calculator.backend.compute.duration`` bleiben gegenüber dem bisherigen
Backend unverändert.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Tracer

from services.backend.config import BackendSettings

DISPATCH_SPAN_NAME: Final[str] = "calculator.dispatch"
CALCULATIONS_METRIC_NAME: Final[str] = "calculator.backend.calculations"
COMPUTE_DURATION_METRIC_NAME: Final[str] = "calculator.backend.compute.duration"
OPERATOR_SERVICE_NAMES: Final[dict[str, str]] = {
    "+": "calc-add",
    "-": "calc-sub",
    "*": "calc-mul",
    "/": "calc-div",
}

_INSTRUMENTATION_NAME: Final[str] = "calculator.backend"


@dataclass(frozen=True)
class BackendTelemetry:
    """Gebündelte Telemetrie-Instrumente des Backends.

    Attributes:
        tracer: Der Tracer für den ``calculator.dispatch``-Span.
        calculations_counter: Zähler ``calculator.backend.calculations``.
        compute_duration: Histogramm ``calculator.backend.compute.duration``
            in Millisekunden.
        tracer_provider: Der aktive ``TracerProvider``.
        meter_provider: Der aktive ``MeterProvider``.

    Beispiel:
        >>> telemetry = BackendTelemetry(
        ...     tracer=tracer,
        ...     calculations_counter=counter,
        ...     compute_duration=histogram,
        ...     tracer_provider=tracer_provider,
        ...     meter_provider=meter_provider,
        ... )
    """

    tracer: Tracer
    calculations_counter: Counter
    compute_duration: Histogram
    tracer_provider: TracerProvider
    meter_provider: MeterProvider


def _resource(service_name: str) -> Resource:
    """Baut die OTel-Resource mit dem Dienstnamen."""
    return Resource.create({"service.name": service_name})


def _tracer_provider(settings: BackendSettings) -> TracerProvider:
    """Baut einen TracerProvider; OTLP-Exporter nur bei gesetztem Endpunkt."""
    provider = TracerProvider(resource=_resource(settings.service_name))
    if settings.otlp_endpoint is not None:
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otlp_endpoint))
        )
    return provider


def _meter_provider(settings: BackendSettings) -> MeterProvider:
    """Baut einen MeterProvider; OTLP-Exporter nur bei gesetztem Endpunkt."""
    if settings.otlp_endpoint is not None:
        reader = PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=settings.otlp_endpoint))
        return MeterProvider(metric_readers=[reader], resource=_resource(settings.service_name))
    return MeterProvider(resource=_resource(settings.service_name))


def create_backend_telemetry(
    settings: BackendSettings,
    *,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
) -> BackendTelemetry:
    """Baut die Backend-Telemetrie (Tracer, Counter und Histogramm) auf.

    Ohne injizierte Provider entstehen eigene SDK-Provider mit der Resource
    ``service.name=settings.service_name``. Ein OTLP/gRPC-Exporter wird nur
    ergänzt, wenn ``settings.otlp_endpoint`` gesetzt ist. Injizierte Provider
    werden unverändert verwendet; ein ``shutdown`` wird hier nicht aufgerufen.

    Args:
        settings: Die Prozesskonfiguration des Backends.
        tracer_provider: Ein injizierbarer ``TracerProvider`` für Tests.
        meter_provider: Ein injizierbarer ``MeterProvider`` für Tests.

    Returns:
        Die gebündelte ``BackendTelemetry``.

    Beispiel:
        >>> telemetry = create_backend_telemetry(BackendSettings())
    """
    effective_tracer = tracer_provider or _tracer_provider(settings)
    effective_meter = meter_provider or _meter_provider(settings)
    tracer = effective_tracer.get_tracer(_INSTRUMENTATION_NAME)
    meter = effective_meter.get_meter(_INSTRUMENTATION_NAME)
    counter = meter.create_counter(CALCULATIONS_METRIC_NAME, unit="1")
    histogram = meter.create_histogram(COMPUTE_DURATION_METRIC_NAME, unit="ms")
    return BackendTelemetry(
        tracer=tracer,
        calculations_counter=counter,
        compute_duration=histogram,
        tracer_provider=effective_tracer,
        meter_provider=effective_meter,
    )


def activate_httpx_instrumentation(tracer_provider: TracerProvider) -> None:
    """Aktiviert die ``HTTPXClientInstrumentor`` mit dem TracerProvider.

    Args:
        tracer_provider: Der ``TracerProvider``, an den die Instrumentierung
            gebunden wird.

    Beispiel:
        >>> activate_httpx_instrumentation(tracer_provider)
    """
    HTTPXClientInstrumentor().instrument(tracer_provider=tracer_provider)
