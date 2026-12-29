#!/usr/bin/env python3
# Linting: ruff check services/frontend/calculation_api.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi

"""Berechnungs- und OTel-Routen des Frontend-BFF.

Das Modul bündelt die Browser-Berechnungs-API (``POST /api/calculate``,
``GET /api/history``, ``GET /api/results/{result_id}``) und die drei
OTel-Ingest-Pfade (``/otel/v1/{traces,metrics,logs}``). Die Abhängigkeiten
stehen im ``CalculationServices``-Dataclass.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response

from services.frontend.auth.sessions import SessionStoreProtocol
from services.frontend.auth.tokens import AUDIENCE_BACKEND, TokenIssuerProtocol
from services.frontend.auth_deps import require_csrf, require_session
from services.frontend.config import FrontendSettings
from services.frontend.grpc_client import (
    BackendGrpcClientProtocol,
    BackendGrpcProtocolError,
    BackendGrpcUnavailableError,
    BackendGrpcValidationError,
)
from services.frontend.mq_reader import (
    ResultStreamError,
    ResultStreamReaderProtocol,
    ResultStreamTimeoutError,
)
from services.frontend.otel_gateway import (
    OtelGatewayError,
    OtelGatewayProtocol,
    OtelSignal,
    exceeds_payload_limit,
    is_supported_content_type,
    is_valid_content_length,
)
from services.frontend.rate_limit import MintRateLimiter
from services.frontend.recent_records import RecentCalculationsReaderProtocol
from services.frontend.recent_records import get as recent_get
from services.frontend.recent_records import history as recent_history
from services.frontend.schemas import (
    CalculateRequest,
    CalculationResponse,
    HistoryResponse,
    Record,
)

_GRPC_UNAVAILABLE_DETAIL: Final[str] = "Der Berechnungsdienst ist derzeit überlastet."
_GRPC_INTERNAL_DETAIL: Final[str] = "Der Berechnungsdienst hat einen internen Fehler gemeldet."
_STREAM_ERROR_DETAIL: Final[str] = "Das Ergebnis konnte nicht abgerufen werden."
_STREAM_TIMEOUT_DETAIL: Final[str] = "Die Berechnung hat das Zeitlimit überschritten."
_HISTORY_ERROR_DETAIL: Final[str] = "Die Historie konnte nicht geladen werden."
_RESULT_NOT_FOUND_DETAIL: Final[str] = "Der Eintrag wurde nicht gefunden."
_OTEL_RATE_LIMIT_DETAIL: Final[str] = "Zu viele Telemetrie-Anfragen."
_OTEL_CONTENT_TYPE_DETAIL: Final[str] = "Der Content-Type ist nicht unterstützt."
_OTEL_CONTENT_LENGTH_DETAIL: Final[str] = "Der Content-Length-Header ist ungültig."
_OTEL_PAYLOAD_DETAIL: Final[str] = "Der Anfragekörper ist zu groß."
_OTEL_UNAVAILABLE_DETAIL: Final[str] = "Der Telemetrie-Dienst ist nicht erreichbar."


@dataclass
class CalculationServices:
    """Bündel aller Abhängigkeiten der Berechnungs- und OTel-Routen.

    Attributes:
        settings: Die Prozesskonfiguration.
        sessions: Der Session-Store des Frontends.
        issuer: Der lokale Token-Aussteller für dienst-interne Tokens.
        grpc_client: Optionaler gRPC-Client zum Backend; ``None`` bedeutet
            ``503`` bei Aufruf.
        result_reader: Optionaler Redis-Stream-Leser; ``None`` bedeutet
            ``503`` bei Aufruf.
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


async def _submit_calculation(
    services: CalculationServices,
    body: CalculateRequest,
    calculation_id: str,
    authorization: str,
) -> None:
    """Übergibt den Auftrag per gRPC und bildet die Fehler ab.

    Args:
        services: Das Abhängigkeits-Bündel.
        body: Der validierte Berechnungsauftrag.
        calculation_id: Die vergebene UUID.
        authorization: Der ``authorization``-Wert.

    Raises:
        HTTPException: ``422``, ``502`` oder ``503`` gemäß Fehlerabbildung.
    """
    grpc_client = services.grpc_client
    if grpc_client is None:
        raise HTTPException(status_code=503, detail=_GRPC_UNAVAILABLE_DETAIL)
    try:
        await grpc_client.submit(
            calculation_id=calculation_id,
            operand_a=body.operand_a,
            operator=body.operator,
            operand_b=body.operand_b,
            authorization=authorization,
        )
    except BackendGrpcValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except BackendGrpcUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail=_GRPC_UNAVAILABLE_DETAIL,
            headers={"Retry-After": str(error.retry_after_seconds)},
        ) from error
    except BackendGrpcProtocolError as error:
        raise HTTPException(status_code=502, detail=_GRPC_INTERNAL_DETAIL) from error


async def _await_result(services: CalculationServices, calculation_id: str) -> CalculationResponse:
    """Wartet auf das Stream-Ergebnis und baut die Antwort.

    Args:
        services: Das Abhängigkeits-Bündel.
        calculation_id: Die UUID des Auftrags.

    Returns:
        Die ``CalculationResponse`` mit Ergebnis und ``created_at``.

    Raises:
        HTTPException: ``502``, ``503`` oder ``504`` gemäß Fehlerabbildung.
    """
    result_reader = services.result_reader
    if result_reader is None:
        raise HTTPException(status_code=503, detail=_GRPC_UNAVAILABLE_DETAIL)
    try:
        result = await result_reader.consume(calculation_id, services.settings.mq_timeout_ms)
    except ResultStreamTimeoutError as error:
        raise HTTPException(status_code=504, detail=_STREAM_TIMEOUT_DETAIL) from error
    except ResultStreamError as error:
        raise HTTPException(status_code=502, detail=_STREAM_ERROR_DETAIL) from error
    if result.status != "ok":
        raise HTTPException(status_code=502, detail=_STREAM_ERROR_DETAIL)
    assert result.operand_a is not None
    assert result.operator is not None
    assert result.operand_b is not None
    assert result.result is not None
    assert result.created_at is not None
    return CalculationResponse(
        calculation_id=calculation_id,
        operand_a=result.operand_a,
        operator=result.operator,
        operand_b=result.operand_b,
        result=result.result,
        created_at=result.created_at,
    )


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
        Backend, das Ergebnis per Redis-``XREAD``.

        Args:
            body: Der validierte Berechnungsauftrag.
            request: Die eingehende Anfrage.

        Returns:
            Die ``CalculationResponse`` mit Ergebnis und ``created_at``.
        """
        _, identity = await require_session(services.sessions, request)
        await require_csrf(services.sessions, request, identity)
        calculation_id = str(uuid4())
        authorization = "Bearer " + services.issuer.issue(
            subject=str(identity.user_id),
            name=identity.username,
            role=identity.role,
            audience=AUDIENCE_BACKEND,
        )
        await _submit_calculation(services, body, calculation_id, authorization)
        return await _await_result(services, calculation_id)

    @router.get("/api/history", response_model=HistoryResponse)
    async def list_calculations(request: Request) -> HistoryResponse:
        """Liefert die Historie gemäß Rollen-Leseregel (Session).

        Args:
            request: Die eingehende Anfrage.

        Returns:
            Die ``HistoryResponse`` mit ``items``.
        """
        _, identity = await require_session(services.sessions, request)
        if services.recent_reader is None:
            raise HTTPException(status_code=502, detail=_HISTORY_ERROR_DETAIL)
        try:
            records = await recent_history(
                services.recent_reader, identity.user_id, identity.role == "admin"
            )
        except Exception as error:
            raise HTTPException(status_code=502, detail=_HISTORY_ERROR_DETAIL) from error
        return HistoryResponse(items=records)

    @router.get("/api/results/{result_id}", response_model=Record)
    async def get_result(result_id: UUID, request: Request) -> Record:
        """Liefert einen einzelnen Eintrag nach Sichtbarkeitsregel (Session).

        Args:
            result_id: Die UUID des angefragten Eintrags (ungültig → ``422``).
            request: Die eingehende Anfrage.

        Returns:
            Den ``Record`` des Eintrags.
        """
        _, identity = await require_session(services.sessions, request)
        if services.recent_reader is None:
            raise HTTPException(status_code=502, detail=_HISTORY_ERROR_DETAIL)
        try:
            record = await recent_get(
                services.recent_reader, str(result_id), identity.user_id, identity.role == "admin"
            )
        except Exception as error:
            raise HTTPException(status_code=502, detail=_HISTORY_ERROR_DETAIL) from error
        if record is None:
            raise HTTPException(status_code=404, detail=_RESULT_NOT_FOUND_DETAIL)
        return record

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
    mint_limiter = MintRateLimiter()

    async def _forward(signal: OtelSignal, request: Request) -> Response:
        """Prüft Session, Rate-Limit und Content und leitet das Signal weiter.

        Args:
            signal: Das Signal (``traces``, ``metrics`` oder ``logs``).
            request: Die eingehende Anfrage.

        Returns:
            Die unverändert durchgereichte Collector-Antwort.
        """
        _, identity = await require_session(services.sessions, request)
        retry = mint_limiter.allow(str(identity.user_id))
        if retry is not None:
            raise HTTPException(
                status_code=429,
                detail=_OTEL_RATE_LIMIT_DETAIL,
                headers={"Retry-After": str(retry)},
            )
        content_type = request.headers.get("content-type")
        if content_type is None or not is_supported_content_type(content_type):
            raise HTTPException(status_code=415, detail=_OTEL_CONTENT_TYPE_DETAIL)
        if not is_valid_content_length(request.headers.get("content-length")):
            raise HTTPException(status_code=400, detail=_OTEL_CONTENT_LENGTH_DETAIL)
        body = await request.body()
        if exceeds_payload_limit(len(body), services.settings.otel_max_payload_bytes):
            raise HTTPException(status_code=413, detail=_OTEL_PAYLOAD_DETAIL)
        gateway = services.otel_gateway
        if gateway is None:
            raise HTTPException(status_code=502, detail=_OTEL_UNAVAILABLE_DETAIL)
        try:
            result = await gateway.forward(signal, body, content_type, identity)
        except OtelGatewayError as error:
            raise HTTPException(status_code=502, detail=_OTEL_UNAVAILABLE_DETAIL) from error
        headers: dict[str, str] = {}
        if result.content_encoding is not None:
            headers["content-encoding"] = result.content_encoding
        return Response(content=result.body, status_code=result.status_code, headers=headers)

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
