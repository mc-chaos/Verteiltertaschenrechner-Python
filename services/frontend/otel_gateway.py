#!/usr/bin/env python3
# Linting: ruff check services/frontend/otel_gateway.py
# Testing: pytest tests/unit/test_frontend_api.py
# Frameworks: ruff, pytest
"""OTLP-HTTP-Weiterleitung und Collector-Statusabfrage."""

import asyncio
import re
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import httpx
from opentelemetry.instrumentation.utils import suppress_instrumentation

_METRIC_LINE = re.compile(
    r"^(?P<name>[A-Za-z_:][A-Za-z0-9_:]*)"
    r"(?:\{[^}]*\})?"
    r"\s+"
    r"(?P<value>[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)"
    r"\s*$"
)


class OtelGatewayUnavailableError(RuntimeError):
    """Der OTel-Collector ist über HTTP nicht erreichbar."""


@dataclass(frozen=True, slots=True)
class CollectorStatus:
    """Health-Status und Span-Zähler des OTel-Collectors."""

    healthy: bool
    accepted_spans: int
    failed_spans: int


@runtime_checkable
class OtelGatewayProtocol(Protocol):
    """Schnittstelle für OTLP-Weiterleitung und Collector-Readiness."""

    async def forward_traces(self, body: bytes, content_type: str) -> int:
        """Leitet einen OTLP-HTTP-Payload weiter und liefert den Upstream-Status."""
        ...

    async def check_collector_status(self) -> CollectorStatus:
        """Liest Health-Endpunkt und Span-Zähler des Collectors."""
        ...


def _sum_metric(metrics_text: str, metric_name: str) -> int:
    """Summiert alle Werte einer Prometheus-Metrik über alle Label-Kombinationen."""
    total = 0.0
    for raw_line in metrics_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _METRIC_LINE.match(line)
        if match is None or match.group("name") != metric_name:
            continue
        total += float(match.group("value"))
    return int(total)


class OtelGateway:
    """Reicht Browser-OTLP an den Collector weiter und fragt dessen Status ab."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        traces_url: str,
        health_url: str,
        metrics_url: str,
    ) -> None:
        """Speichert HTTP-Client und Collector-Endpunkte.

        Args:
            client: Async-HTTP-Client mit begrenztem Timeout.
            traces_url: OTLP/HTTP-Ziel des Collectors.
            health_url: Health-Endpunkt des Collectors.
            metrics_url: Prometheus-Metriken des Collectors.
        """
        self._client = client
        self._traces_url = traces_url
        self._health_url = health_url
        self._metrics_url = metrics_url

    async def forward_traces(self, body: bytes, content_type: str) -> int:
        """Leitet einen OTLP-Payload an ``/v1/traces`` weiter.

        Args:
            body: Rohe OTLP-Bytes (maximal vom Aufrufer begrenzt).
            content_type: Ursprünglicher ``Content-Type``-Header.

        Returns:
            Der HTTP-Status des Collectors.

        Raises:
            OtelGatewayUnavailableError: Wenn der Collector nicht erreichbar ist.
        """
        try:
            with suppress_instrumentation():
                response = await self._client.post(
                    self._traces_url,
                    content=body,
                    headers={"content-type": content_type},
                )
        except httpx.HTTPError as exc:
            raise OtelGatewayUnavailableError(
                f"OTel-Collector unter {self._traces_url} ist nicht erreichbar."
            ) from exc
        return response.status_code

    async def check_collector_status(self) -> CollectorStatus:
        """Prüft Health und Metriken parallel und liefert den Collector-Status."""
        with suppress_instrumentation():
            health_response, metrics_response = await asyncio.gather(
                self._client.get(self._health_url),
                self._client.get(self._metrics_url),
                return_exceptions=True,
            )

        healthy = (
            not isinstance(health_response, BaseException) and health_response.status_code == 200
        )
        accepted_spans = 0
        failed_spans = 0
        if not isinstance(metrics_response, BaseException) and metrics_response.status_code == 200:
            accepted_spans = _sum_metric(
                metrics_response.text,
                "otelcol_receiver_accepted_spans",
            )
            failed_spans = _sum_metric(
                metrics_response.text,
                "otelcol_exporter_send_failed_spans",
            )

        return CollectorStatus(
            healthy=healthy,
            accepted_spans=accepted_spans,
            failed_spans=failed_spans,
        )
