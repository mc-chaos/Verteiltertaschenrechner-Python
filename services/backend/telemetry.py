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

from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider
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


def create_backend_telemetry(
    settings: BackendSettings,
    *,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
) -> BackendTelemetry:
    """Baut die Backend-Telemetrie (Tracer, Counter und Histogramm) auf.

    Ohne injizierte Provider entstehen eigene SDK-Provider mit der Resource
    ``service.name=settings.service_name``. Ein OTLP/gRPC-Exporter wird nur
    ergänzt, wenn ``settings.otlp_endpoint`` gesetzt ist. Der Tracer trägt
    den Spann-Namen ``calculator.dispatch``; der Counter heißt
    ``calculator.backend.calculations`` (Unit ``"1"``), das Histogramm
    ``calculator.backend.compute.duration`` (Unit ``"ms"``).

    Args:
        settings: Die Prozesskonfiguration des Backends.
        tracer_provider: Ein injizierbarer ``TracerProvider`` für Tests.
        meter_provider: Ein injizierbarer ``MeterProvider`` für Tests.

    Returns:
        Die gebündelte ``BackendTelemetry``.

    Raises:
        NotImplementedError: Solange TASK-58 den Aufbau nicht umsetzt.
    """
    raise NotImplementedError("TASK-58: noch nicht implementiert")


def activate_httpx_instrumentation(tracer_provider: TracerProvider) -> None:
    """Aktiviert die ``HTTPXClientInstrumentor`` mit dem TracerProvider.

    Args:
        tracer_provider: Der ``TracerProvider``, an den die Instrumentierung
            gebunden wird.

    Raises:
        NotImplementedError: Solange TASK-58 die Instrumentierung nicht
            umsetzt.
    """
    raise NotImplementedError("TASK-58: noch nicht implementiert")
