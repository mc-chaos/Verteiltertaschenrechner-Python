#!/usr/bin/env python3
# Linting: ruff check services/frontend/otel_gateway.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi, httpx

"""OTel-Gateway: Weiterleitung der Browser-OTLP-Signale an den Collector.

Das Modul kapselt die drei Ingest-Pfade (``traces``, ``metrics``, ``logs``) und
reicht die Collector-Antwort (Status, Body, ``Content-Encoding``) unverändert
durch. Vor der Weiterleitung prüft es Content-Type, Content-Length und
Payload-Größe; der Collector-Aufruf trägt ein kurzlebiges ``aud=otlp-collector``-
Token aus der Session.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal, Protocol

from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.tokens import TokenIssuerProtocol

type OtelSignal = Literal["traces", "metrics", "logs"]

SUPPORTED_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    {"application/json", "application/x-protobuf"}
)


class OtelGatewayError(Exception):
    """Der OTel-Collector ist nicht erreichbar → ``HTTP 502``."""


@dataclass(frozen=True)
class OtelForwardResult:
    """Die unverändert durchzureichende Collector-Antwort.

    Attributes:
        status_code: Der HTTP-Status des Collectors.
        body: Der Antwortkörper (Bytes).
        content_encoding: Der optionale ``Content-Encoding``-Header des
            Collectors.
    """

    status_code: int
    body: bytes
    content_encoding: str | None = None


class OtelGatewayProtocol(Protocol):
    """Vertrag für die Weiterleitung eines OTLP-Signals an den Collector."""

    async def forward(
        self,
        signal: OtelSignal,
        body: bytes,
        content_type: str,
        session: SessionIdentity,
    ) -> OtelForwardResult:
        """Leitet ein OTLP-Signal an den passenden Collector-Endpunkt weiter.

        Args:
            signal: Das Signal (``traces``, ``metrics`` oder ``logs``).
            body: Der rohe OTLP-Payload (Bytes).
            content_type: Der ``Content-Type`` des Aufrufs.
            session: Die geprüfte Session, aus der das ``aud=otlp-collector``-
                Token gemintet wird.

        Returns:
            Die ``OtelForwardResult`` mit Status, Body und ``Content-Encoding``.

        Raises:
            OtelGatewayError: Wenn der Collector nicht erreichbar ist.
        """
        ...


class OtelGateway:
    """HTTP-Implementierung des ``OtelGatewayProtocol`` (TASK-61)."""

    def __init__(
        self,
        issuer: TokenIssuerProtocol,
        *,
        traces_url: str,
        metrics_url: str,
        logs_url: str,
        ca_cert_file: str | None = None,
        request_timeout_seconds: float = 5.0,
    ) -> None:
        """Initialisiert das Gateway mit Aussteller und Endpunkt-URLs.

        Args:
            issuer: Der lokale Token-Aussteller für das ``aud=otlp-collector``-
                Token.
            traces_url: Upstream-URL des Traces-Empfängers.
            metrics_url: Upstream-URL des Metriken-Empfängers.
            logs_url: Upstream-URL des Logs-Empfängers.
            ca_cert_file: Optionale CA-Zertifikatsdatei für den SSL-Kontext.
            request_timeout_seconds: Zeitlimit des Upstream-Aufrufs in Sekunden.
        """
        self._issuer = issuer
        self._traces_url = traces_url
        self._metrics_url = metrics_url
        self._logs_url = logs_url
        self._ca_cert_file = ca_cert_file
        self._request_timeout_seconds = request_timeout_seconds

    async def forward(
        self,
        signal: OtelSignal,
        body: bytes,
        content_type: str,
        session: SessionIdentity,
    ) -> OtelForwardResult:
        """Leitet ein OTLP-Signal an den passenden Collector-Endpunkt weiter.

        Args:
            signal: Das Signal (``traces``, ``metrics`` oder ``logs``).
            body: Der rohe OTLP-Payload (Bytes).
            content_type: Der ``Content-Type`` des Aufrufs.
            session: Die geprüfte Session für das Token.

        Returns:
            Die ``OtelForwardResult`` mit Status, Body und ``Content-Encoding``.

        Raises:
            NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
        """
        raise NotImplementedError("TASK-61: noch nicht implementiert")


def is_supported_content_type(content_type: str | None) -> bool:
    """Prüft, ob der Content-Type für OTLP erlaubt ist.

    Erlaubt sind ``application/json`` und ``application/x-protobuf``, jeweils
    auch mit Parametern (z. B. ``; charset=utf-8``). Anderes → ``HTTP 415``.

    Args:
        content_type: Der rohe ``Content-Type``-Header.

    Returns:
        ``True``, wenn der Content-Type (ohne Parameter) erlaubt ist.

    Raises:
        NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
    """
    raise NotImplementedError("TASK-61: noch nicht implementiert")


def is_valid_content_length(value: str | None) -> bool:
    """Prüft, ob der ``Content-Length``-Header syntaktisch gültig ist.

    Ein gesetzter Header muss eine nicht-negative Ganzzahl sein; sonst
    ``HTTP 400``.

    Args:
        value: Der rohe ``Content-Length``-Header.

    Returns:
        ``True``, wenn der Header fehlt oder eine gültige Ganzzahl trägt.

    Raises:
        NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
    """
    raise NotImplementedError("TASK-61: noch nicht implementiert")


def exceeds_payload_limit(body_size: int, max_bytes: int) -> bool:
    """Prüft, ob die Payload-Größe das Limit überschreitet (``HTTP 413``).

    Args:
        body_size: Die Größe des gelesenen Bodys in Bytes.
        max_bytes: Das erlaubte Maximum (``OTEL_MAX_PAYLOAD_BYTES``).

    Returns:
        ``True``, wenn ``body_size`` größer als ``max_bytes`` ist.

    Raises:
        NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
    """
    raise NotImplementedError("TASK-61: noch nicht implementiert")
