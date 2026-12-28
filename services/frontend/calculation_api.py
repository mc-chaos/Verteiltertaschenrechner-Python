#!/usr/bin/env python3
# Linting: ruff check services/frontend/calculation_api.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi

"""Berechnungs- und OTel-Routen des Frontend-BFF.

Das Modul bündelt die Browser-Berechnungs-API (``POST /api/calculate``,
``GET /api/history``, ``GET /api/results/{result_id}``) und die drei
OTel-Ingest-Pfade (``/otel/v1/{traces,metrics,logs}``). Die Abhängigkeiten
stehen im ``CalculationServices``-Dataclass; die Implementierung der Handler
folgt in der Umsetzungsphase (TASK-61).
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Request, Response

from services.frontend.auth.sessions import SessionStoreProtocol
from services.frontend.auth.tokens import TokenIssuerProtocol
from services.frontend.config import FrontendSettings
from services.frontend.grpc_client import BackendGrpcClientProtocol
from services.frontend.mq_reader import ResultStreamReaderProtocol
from services.frontend.otel_gateway import OtelGatewayProtocol, OtelSignal
from services.frontend.recent_records import RecentCalculationsReaderProtocol
from services.frontend.schemas import (
    CalculateRequest,
    CalculationResponse,
    HistoryResponse,
    Record,
)


@dataclass
class CalculationServices:
    """Bündel aller Abhängigkeiten der Berechnungs- und OTel-Routen.

    Attributes:
        settings: Die Prozesskonfiguration.
        sessions: Der Session-Store des Frontends.
        issuer: Der lokale Token-Aussteller für dienst-interne Tokens.
        grpc_client: Optionaler gRPC-Client zum Backend; ``None`` bedeutet
            ``503``/``502`` bei Aufruf.
        result_reader: Optionaler Redis-Stream-Leser; ``None`` bedeutet
            ``504`` bei Aufruf.
        recent_reader: Optionaler Historien-Leser; ``None`` bedeutet
            ``502`` bei Aufruf.
        otel_gateway: Optionales OTel-Gateway; ``None`` bedeutet ``502`` bei
            Aufruf.

    Beispiel:
        >>> CalculationServices(settings, sessions, issuer)
        CalculationServices(...)
    """

    settings: FrontendSettings
    sessions: SessionStoreProtocol
    issuer: TokenIssuerProtocol
    grpc_client: BackendGrpcClientProtocol | None = None
    result_reader: ResultStreamReaderProtocol | None = None
    recent_reader: RecentCalculationsReaderProtocol | None = None
    otel_gateway: OtelGatewayProtocol | None = None


def build_calculation_router(services: CalculationServices) -> APIRouter:
    """Baut den APIRouter mit den drei Berechnungs-Routen.

    Args:
        services: Das Abhängigkeits-Bündel der Berechnungs-Routen.

    Returns:
        Den konfigurierten ``APIRouter``.
    """
    router = APIRouter()

    @router.post("/api/calculate", status_code=200, response_model=CalculationResponse)
    async def calculate(body: CalculateRequest, request: Request) -> CalculationResponse:
        """Nimmt eine Berechnung entgegen (Session + CSRF) und liefert das Ergebnis.

        Der Eigentümer kommt aus der Session; der Auftrag läuft per gRPC an das
        Backend, das Ergebnis per Redis-``XREAD``. Fehler: ``401`` ohne Session,
        ``403`` CSRF, ``422`` Backend-``INVALID_ARGUMENT``, ``502`` Fehler-Event
        oder Infrastruktur, ``503`` mit ``Retry-After`` bei Überlast, ``504`` bei
        ``XREAD``-Timeout.

        Args:
            body: Der validierte Berechnungsauftrag.
            request: Die eingehende Anfrage.

        Returns:
            Die ``CalculationResponse`` mit Ergebnis und ``created_at``.

        Raises:
            NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
        """
        raise NotImplementedError("TASK-61: noch nicht implementiert")

    @router.get("/api/history", response_model=HistoryResponse)
    async def list_calculations(request: Request) -> HistoryResponse:
        """Liefert die Historie gemäß Rollen-Leseregel (Session).

        Ein ``user`` sieht die neuesten zehn eigenen Einträge, ein ``admin`` die
        Union der neuesten zehn je Eigentümer (maximal 30), sortiert nach
        ``created_at DESC, id DESC``.

        Args:
            request: Die eingehende Anfrage.

        Returns:
            Die ``HistoryResponse`` mit ``items``.

        Raises:
            NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
        """
        raise NotImplementedError("TASK-61: noch nicht implementiert")

    @router.get("/api/results/{result_id}", response_model=Record)
    async def get_result(result_id: str, request: Request) -> Record:
        """Liefert einen einzelnen Eintrag nach Sichtbarkeitsregel (Session).

        Der Eigentümer liest seinen Eintrag immer; fremde ``done``/``error`` nur
        für ``admin``, fremde ``timeout`` auch für ``admin`` nicht. Jeder
        Fehlschlag antwortet einheitlich mit ``404``.

        Args:
            result_id: Die UUID des angefragten Eintrags (ungültig → ``422``).
            request: Die eingehende Anfrage.

        Returns:
            Den ``Record`` des Eintrags.

        Raises:
            NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
        """
        raise NotImplementedError("TASK-61: noch nicht implementiert")

    return router


def build_otel_router(services: CalculationServices) -> APIRouter:
    """Baut den APIRouter mit den drei OTel-Ingest-Pfaden.

    Alle Pfade erfordern eine gültige Session, aber kein CSRF-Token. Andere
    Pfade unter ``/otel/`` bleiben unregistriert und liefern ``404``.

    Args:
        services: Das Abhängigkeits-Bündel der OTel-Routen.

    Returns:
        Den konfigurierten ``APIRouter``.
    """
    router = APIRouter()

    async def _forward(signal: OtelSignal, request: Request) -> Response:
        """Prüft Session und Content-Type/Größe und leitet das Signal weiter.

        Args:
            signal: Das Signal (``traces``, ``metrics`` oder ``logs``).
            request: Die eingehende Anfrage.

        Returns:
            Die unverändert durchgereichte Collector-Antwort.

        Raises:
            NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
        """
        raise NotImplementedError("TASK-61: noch nicht implementiert")

    @router.post("/otel/v1/traces")
    async def ingest_traces(request: Request) -> Response:
        """Nimmt OTLP-Traces entgegen (nur Session, kein CSRF)."""
        return await _forward("traces", request)

    @router.post("/otel/v1/metrics")
    async def ingest_metrics(request: Request) -> Response:
        """Nimmt OTLP-Metriken entgegen (nur Session, kein CSRF)."""
        return await _forward("metrics", request)

    @router.post("/otel/v1/logs")
    async def ingest_logs(request: Request) -> Response:
        """Nimmt OTLP-Logs entgegen (nur Session, kein CSRF)."""
        return await _forward("logs", request)

    return router
