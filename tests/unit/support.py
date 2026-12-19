#!/usr/bin/env python3
# Linting: ruff check tests/unit/support.py
# Testing: pytest tests/unit
# Frameworks: ruff, pytest
"""Gemeinsame Fakes und Helfer für die Unit-Tests.

Die Module unter ``tests/unit`` importieren hier die mehrfach identisch
definierten Test-Doubles und Hilfsfunktionen, statt sie je Datei zu
duplizieren.
"""

from __future__ import annotations

from functools import cache
from typing import Any, cast

import httpx
from opentelemetry.sdk.metrics.export import InMemoryMetricReader

from services.frontend.auth.tokens import TokenIssuer
from services.frontend.config import FrontendSettings

ISSUER = "http://frontend:8000"


class FakeClock:
    """Steuerbare Uhr in Sekunden für deterministische Zeitfenstertests."""

    def __init__(self, now: float = 1000.0) -> None:
        """Startet die Uhr bei einem festen Zeitpunkt."""
        self.now = now

    def __call__(self) -> float:
        """Liefert die aktuelle Fake-Zeit."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Verschiebt die Uhr um die angegebenen Sekunden."""
        self.now += seconds


class FakeRateLimiter:
    """Ersatz für den Minting-Limiter mit konfigurierbarer Entscheidung."""

    def __init__(self, retry_after: int | None = None) -> None:
        """Speichert die Limiter-Antwort und initialisiert das Schlüsselprotokoll."""
        self.retry_after = retry_after
        self.keys: list[str] = []

    def allow(self, key: str) -> int | None:
        """Zeichnet den Schlüssel auf und liefert ``None`` oder Retry-After."""
        self.keys.append(key)
        return self.retry_after


def settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und Instrumentierung."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
    )


@cache
def issuer(*, issuer: str = ISSUER, ttl_seconds: int = 60) -> TokenIssuer:
    """Liefert den Test-Aussteller je Konfiguration einmalig (RSA-Erzeugung ist teuer)."""
    return TokenIssuer(issuer=issuer, ttl_seconds=ttl_seconds)


def json_body(response: httpx.Response) -> dict[str, Any]:
    """Liefert den JSON-Body als Objekt."""
    return cast(dict[str, Any], response.json())


def metric_points(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """Sammelt alle Datenpunkte einer Metrik aus einem In-Memory-Reader."""
    points: list[Any] = []
    data = reader.get_metrics_data()
    if data is None:
        return points
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    points.extend(cast(Any, metric.data).data_points)
    return points
