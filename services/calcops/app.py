#!/usr/bin/env python3
# Linting: ruff check services/calcops/app.py
# Testing: pytest tests/unit/test_calcops_api.py
# Frameworks: ruff, pytest

"""FastAPI-Anwendung für genau einen Berechnungs-Operator.

Ein calcops-Service stellt ``POST /compute`` für die eigentliche Berechnung
und ``GET /healthz`` als Liveness-Endpunkt bereit. Die Telemetrie folgt dem
OTel-Vertrag der Spezifikation.
"""

from fastapi import FastAPI
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider

from services.calcops.config import CalcopsSettings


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
            Spans.
        meter_provider: Ein injizierbarer ``MeterProvider`` für Tests von
            Metriken.

    Returns:
        Die konfigurierte ``FastAPI``-Anwendung.

    Endpunkte:
        ``POST /compute`` berechnet aus ``operand_a`` und ``operand_b`` das
        Ergebnis; ``GET /healthz`` antwortet mit ``{"status": "ok"}`` und
        erzeugt keinen Server-Span.

    OTel-Vertrag:
        - Span ``calculator.compute`` mit den Attributen
          ``calculation.operator`` und ``calculation.service``;
        - Counter ``calculator.calcops.computations`` mit den Labels
          ``operator`` und ``status`` (nur ``ok`` oder ``error``);
        - Histogramm ``calculator.calcops.compute.duration`` in Millisekunden.

    Beispiel:
        >>> create_calcops_app()
        Traceback (most recent call last):
        ...
        NotImplementedError: TASK-54: noch nicht implementiert
    """
    raise NotImplementedError("TASK-54: noch nicht implementiert")
