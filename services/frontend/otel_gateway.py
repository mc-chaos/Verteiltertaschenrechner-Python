#!/usr/bin/env python3
# Linting: ruff check services/frontend/otel_gateway.py
# Testing: pytest tests/unit/test_frontend_otel_gateway.py tests/unit/test_frontend_otel_proxy.py tests/unit/test_frontend_otel_tls.py tests/unit/test_frontend_self_tracing.py
# Frameworks: ruff, pytest
"""OTLP-HTTP-Weiterleitung und Collector-Statusabfrage."""

import asyncio
import re
import ssl
from dataclasses import dataclass, field
from typing import Literal, Protocol, cast, runtime_checkable

import httpx
from opentelemetry.instrumentation.utils import suppress_instrumentation

_METRIC_LINE = re.compile(
    r"^(?P<name>[A-Za-z_:][A-Za-z0-9_:]*)"
    r"(?:\{(?P<labels>[^}]*)\})?"
    r"\s+"
    r"(?P<value>[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)"
    r"\s*$"
)
_LABEL_PAIR = re.compile(r'(?P<name>[A-Za-z_][A-Za-z0-9_]*)="(?P<value>[^"]*)"')


class OtelGatewayUnavailableError(RuntimeError):
    """Der OTel-Collector ist über HTTP nicht erreichbar."""


def build_otel_http_client(
    *,
    timeout: float,
    ca_cert_file: str | None = None,
) -> httpx.AsyncClient:
    """Erzeugt den HTTPX-Client für den OTel-Gateway.

    Args:
        timeout: Zeitlimit in Sekunden für alle Requests.
        ca_cert_file: CA-Datei für TLS; wird als prüfender ``ssl.SSLContext``
            geladen. ``None`` oder leer nutzt die HTTPX-Voreinstellung.

    Returns:
        Ein nicht verbundener ``httpx.AsyncClient``.
    """
    if ca_cert_file:
        return httpx.AsyncClient(
            timeout=timeout,
            verify=ssl.create_default_context(cafile=ca_cert_file),
        )
    return httpx.AsyncClient(timeout=timeout, verify=True)


@dataclass(frozen=True, slots=True)
class OtlpForwardResult:
    """Antwort des OTel-Collectors auf eine OTLP-Weiterleitung."""

    status_code: int
    body: bytes = b""
    content_encoding: str | None = None


@dataclass(frozen=True, slots=True)
class CollectorStatus:
    """Health-Status und Signal-Zähler des OTel-Collectors."""

    healthy: bool
    accepted_spans: int
    failed_spans: int
    refused_spans: int = 0
    accepted_metric_points: int = 0
    accepted_log_records: int = 0
    accepted_spans_by_receiver: dict[str, int] = field(default_factory=dict[str, int])


@runtime_checkable
class OtelGatewayProtocol(Protocol):
    """Schnittstelle für OTLP-Weiterleitung und Collector-Readiness."""

    async def forward_signal(
        self,
        signal: Literal["traces", "metrics", "logs"],
        body: bytes,
        content_type: str,
        bearer_token: str,
    ) -> OtlpForwardResult:
        """Leitet einen OTLP-HTTP-Payload eines Signals weiter."""
        ...

    async def check_collector_status(self) -> CollectorStatus:
        """Liest Health-Endpunkt und Signal-Zähler des Collectors."""
        ...


def _metric_sums(metrics_text: str) -> dict[str, float]:
    """Summiert alle Werte je Prometheus-Metrikname über alle Label-Kombinationen."""
    totals: dict[str, float] = {}
    for raw_line in metrics_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _METRIC_LINE.match(line)
        if match is None:
            continue
        name = match.group("name")
        totals[name] = totals.get(name, 0.0) + float(match.group("value"))
    return totals


def _metric_label_sums(
    metrics_text: str,
    metric_name: str,
    label_name: str,
) -> dict[str, int]:
    """Summiert eine Prometheus-Metrik je Wert eines Labels.

    Args:
        metrics_text: Rohe Prometheus-Ausgabe des Collectors.
        metric_name: Name der auszuwertenden Metrik.
        label_name: Label, dessen Werte die Aufschlüsselung bilden.

    Returns:
        Label-Wert auf ganzzahlige Summe abgebildet; Zeilen ohne dieses Label
        werden übersprungen, weil sie keiner Quelle zuordenbar sind.
    """
    totals: dict[str, int] = {}
    for raw_line in metrics_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = _METRIC_LINE.match(line)
        if match is None or match.group("name") != metric_name:
            continue
        labels = match.group("labels") or ""
        for pair in _LABEL_PAIR.finditer(labels):
            if pair.group("name") == label_name:
                key = pair.group("value")
                totals[key] = totals.get(key, 0) + int(float(match.group("value")))
                break
    return totals


class OtelGateway:
    """Reicht Browser-OTLP an den Collector weiter und fragt dessen Status ab."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        traces_url: str,
        health_url: str,
        metrics_url: str,
        metrics_export_url: str | None = None,
        logs_export_url: str | None = None,
    ) -> None:
        """Speichert HTTP-Client und Collector-Endpunkte.

        Args:
            client: Async-HTTP-Client mit begrenztem Timeout.
            traces_url: OTLP/HTTP-Ziel für Traces.
            health_url: Health-Endpunkt des Collectors.
            metrics_url: Prometheus-Metriken des Collectors.
            metrics_export_url: OTLP/HTTP-Ziel für Metriken; sonst abgeleitet.
            logs_export_url: OTLP/HTTP-Ziel für Logs; sonst abgeleitet.
        """
        self._client = client
        base_url = traces_url.rsplit("/v1/", 1)[0]
        self._signal_urls: dict[Literal["traces", "metrics", "logs"], str] = {
            "traces": traces_url,
            "metrics": metrics_export_url or f"{base_url}/v1/metrics",
            "logs": logs_export_url or f"{base_url}/v1/logs",
        }
        self._health_url = health_url
        self._metrics_url = metrics_url

    async def forward_signal(
        self,
        signal: Literal["traces", "metrics", "logs"],
        body: bytes,
        content_type: str,
        bearer_token: str,
    ) -> OtlpForwardResult:
        """Leitet einen OTLP-Payload an ``/v1/{signal}`` weiter.

        Args:
            signal: OTLP-Signal, das weitergeleitet wird.
            body: Rohe OTLP-Bytes (maximal vom Aufrufer begrenzt).
            content_type: Ursprünglicher ``Content-Type``-Header.
            bearer_token: Kurzlebiges Token für den Collector.

        Returns:
            Status, roher Antwort-Body und ``Content-Encoding`` des Collectors.

        Raises:
            OtelGatewayUnavailableError: Wenn der Collector nicht erreichbar ist.
        """
        target_url = self._signal_urls[signal]
        request = self._client.build_request(
            "POST",
            target_url,
            content=body,
            headers={
                "content-type": content_type,
                "authorization": f"Bearer {bearer_token}",
            },
        )
        try:
            with suppress_instrumentation():
                response = await self._client.send(request, stream=True)
                try:
                    # Direkt den Stream lesen: ``aiter_raw`` verweigert bereits
                    # gelesene Antworten (``Response(content=...)``, etwa im
                    # MockTransport), obwohl deren Rohbytes noch im Stream liegen.
                    stream = cast(httpx.AsyncByteStream, response.stream)
                    chunks = [chunk async for chunk in stream]
                    raw_body = b"".join(chunks)
                finally:
                    await response.aclose()
        except httpx.HTTPError as exc:
            raise OtelGatewayUnavailableError(
                f"OTel-Collector unter {target_url} ist nicht erreichbar."
            ) from exc
        return OtlpForwardResult(
            status_code=response.status_code,
            body=raw_body,
            content_encoding=response.headers.get("content-encoding"),
        )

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
        refused_spans = 0
        accepted_metric_points = 0
        accepted_log_records = 0
        accepted_spans_by_receiver: dict[str, int] = {}
        if not isinstance(metrics_response, BaseException) and metrics_response.status_code == 200:
            metric_sums = _metric_sums(metrics_response.text)
            accepted_spans = int(metric_sums.get("otelcol_receiver_accepted_spans", 0.0))
            accepted_spans_by_receiver = _metric_label_sums(
                metrics_response.text,
                "otelcol_receiver_accepted_spans",
                "receiver",
            )
            failed_spans = int(metric_sums.get("otelcol_exporter_send_failed_spans", 0.0))
            refused_spans = int(metric_sums.get("otelcol_receiver_refused_spans", 0.0))
            accepted_metric_points = int(
                metric_sums.get("otelcol_receiver_accepted_metric_points", 0.0)
            )
            accepted_log_records = int(
                metric_sums.get("otelcol_receiver_accepted_log_records", 0.0)
            )

        return CollectorStatus(
            healthy=healthy,
            accepted_spans=accepted_spans,
            failed_spans=failed_spans,
            refused_spans=refused_spans,
            accepted_metric_points=accepted_metric_points,
            accepted_log_records=accepted_log_records,
            accepted_spans_by_receiver=accepted_spans_by_receiver,
        )
