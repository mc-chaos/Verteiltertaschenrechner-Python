#!/usr/bin/env python3
# Linting: ruff check services/frontend/app.py
# Testing: pytest tests/unit/test_frontend_api.py
# Frameworks: ruff, pytest
"""FastAPI-Anwendung des Frontend-Service.

Die Fabrik :func:`create_frontend_app` akzeptiert für jeden Randdienst ein
optionales Protokoll. Werden keine Implementierungen injiziert, erzeugt der
Lifespan echte ``httpx``-, ``redis.asyncio``- und ``asyncpg``-Verbindungen
sowie den OTLP/gRPC-Relay. Tests injizieren Fakes und laufen ohne I/O.
"""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal, cast
from uuid import uuid4

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import httpx
import redis.asyncio as redis_asyncio
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.asyncpg import (  # pyright: ignore[reportMissingTypeStubs]
    AsyncPGInstrumentor,
)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.trace import TracerProvider

from services.frontend.config import FrontendSettings
from services.frontend.mq_reader import (
    BackendComputationError,
    ResultStreamClient,
    ResultStreamReader,
    ResultStreamReaderProtocol,
    ResultStreamUnavailableError,
    ResultTimeoutError,
)
from services.frontend.otel_gateway import (
    CollectorStatus,
    OtelGateway,
    OtelGatewayProtocol,
    OtelGatewayUnavailableError,
)
from services.frontend.recent_records import (
    DatabasePool,
    RecentCalculationsReader,
    RecentCalculationsReaderProtocol,
)
from services.frontend.soap_client import (
    BackendSoapClient,
    BackendSoapClientProtocol,
    SoapTransportError,
)
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.models import (
    CalculateApiRequest,
    CalculationRecord,
    SubmitCalculationCommand,
)
from services.shared.otel import AsyncTcpRelay, configure_otel
from services.shared.soap_protocol import SoapClientFaultError, SoapEnvelopeError

_ALLOWED_OTLP_CONTENT_TYPES = {"application/json", "application/x-protobuf"}
_EXCLUDE_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]


@dataclass(slots=True)
class FrontendServices:
    """Veränderlicher Container für die zur Laufzeit gebundenen Randdienste."""

    soap_client: BackendSoapClientProtocol | None = None
    mq_reader: ResultStreamReaderProtocol | None = None
    recent_reader: RecentCalculationsReaderProtocol | None = None
    otel_gateway: OtelGatewayProtocol | None = None


def _require[T](value: T | None, label: str) -> T:
    """Liefert einen gebundenen Dienst oder antwortet mit ``503``.

    Args:
        value: Optionaler Dienst aus dem Container.
        label: Deutschsprachiger Name für die Fehlermeldung.

    Returns:
        Der gebundene Dienst.

    Raises:
        HTTPException: Wenn der Dienst noch nicht initialisiert ist.
    """
    if value is None:
        raise HTTPException(status_code=503, detail=f"{label} ist noch nicht bereit.")
    return value


async def _read_limited_body(request: Request, limit: int) -> bytes:
    """Liest den Request-Body und erzwingt ein striktes Byte-Limit.

    Args:
        request: Eingehender Starlette-Request.
        limit: Maximal erlaubte Body-Größe in Bytes.

    Returns:
        Vollständiger Body als Bytes.

    Raises:
        HTTPException: ``413`` bei Überschreitung, ``400`` bei ungültigem
            ``Content-Length``-Header.
    """
    declared_length = request.headers.get("content-length")
    if declared_length is not None:
        try:
            declared = int(declared_length)
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="Der Content-Length-Header ist ungültig.",
            ) from exc
        if declared > limit:
            raise HTTPException(
                status_code=413,
                detail=f"OTLP-Payload überschreitet das Limit von {limit} Bytes.",
            )

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=413,
                detail=f"OTLP-Payload überschreitet das Limit von {limit} Bytes.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


async def _start_runtime(
    services: FrontendServices,
    settings: FrontendSettings,
    provider: TracerProvider,
    closers: list[Callable[[], Awaitable[None]]],
) -> AsyncTcpRelay | None:
    """Erzeugt alle nicht injizierten Randdienste und startet den gRPC-Relay.

    Args:
        services: Container, dessen fehlende Randdienste gebunden werden.
        settings: Laufzeitkonfiguration für URLs, Pools und Relay-Ziel.
        provider: TracerProvider für den MQ-Reader.
        closers: Wird um asynchrone Cleanup-Callables der erzeugten Dienste
            ergänzt; der Aufrufer führt sie beim Herunterfahren in umgekehrter
            Reihenfolge aus.

    Returns:
        Der gestartete Relay oder ``None``, wenn ``enable_grpc_relay`` aus ist.
    """
    if services.soap_client is None:
        soap_http = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=settings.soap_connect_timeout,
                read=settings.soap_read_timeout,
                write=settings.soap_read_timeout,
                pool=settings.soap_connect_timeout,
            )
        )
        services.soap_client = BackendSoapClient(soap_http, settings.backend_soap_url)
        closers.append(soap_http.aclose)

    if services.mq_reader is None:
        connection_pool = redis_asyncio.ConnectionPool.from_url(  # pyright: ignore[reportUnknownMemberType]
            settings.redis_url(),
            max_connections=settings.redis_max_connections,
            decode_responses=True,
        )
        redis_client = redis_asyncio.Redis(connection_pool=connection_pool)
        services.mq_reader = ResultStreamReader(
            cast(ResultStreamClient, redis_client),
            tracer=provider.get_tracer("calculator.frontend.mq"),
        )
        closers.append(redis_client.aclose)

    if services.recent_reader is None:
        db_pool = await asyncpg.create_pool(  # pyright: ignore[reportUnknownMemberType]
            dsn=settings.database_dsn(),
            min_size=settings.database_pool_min_size,
            max_size=settings.database_pool_max_size,
            reset=reset_stateless_pg_connection,
        )
        services.recent_reader = RecentCalculationsReader(cast(DatabasePool, db_pool))
        closers.append(db_pool.close)

    if services.otel_gateway is None:
        otel_http = httpx.AsyncClient(timeout=settings.otel_request_timeout)
        services.otel_gateway = OtelGateway(
            otel_http,
            traces_url=settings.otel_traces_url,
            health_url=settings.otel_health_url,
            metrics_url=settings.otel_metrics_url,
        )
        closers.append(otel_http.aclose)

    if not settings.enable_grpc_relay:
        return None
    relay = AsyncTcpRelay()
    await relay.start(
        settings.relay_listen_host,
        settings.relay_listen_port,
        settings.collector_grpc_host,
        settings.collector_grpc_port,
    )
    return relay


def create_frontend_app(
    settings: FrontendSettings | None = None,
    soap_client: BackendSoapClientProtocol | None = None,
    mq_reader: ResultStreamReaderProtocol | None = None,
    recent_reader: RecentCalculationsReaderProtocol | None = None,
    otel_gateway: OtelGatewayProtocol | None = None,
    tracer_provider: TracerProvider | None = None,
) -> FastAPI:
    """Erzeugt die FastAPI-Anwendung des Frontend-Service.

    Args:
        settings: Laufzeiteinstellungen; ohne Angabe aus der Umgebung.
        soap_client: Optionaler SOAP-Client (Test-Injektion).
        mq_reader: Optionaler Redis-Stream-Reader (Test-Injektion).
        recent_reader: Optionaler Historien-Reader (Test-Injektion).
        otel_gateway: Optionales OTel-Gateway (Test-Injektion).
        tracer_provider: Optionaler TracerProvider; sonst wird einer erzeugt.

    Returns:
        Konfigurierte FastAPI-Anwendung.
    """
    effective_settings = settings if settings is not None else FrontendSettings.from_env()
    owns_provider = tracer_provider is None
    provider = (
        tracer_provider
        if tracer_provider is not None
        else configure_otel(
            effective_settings.service_name,
            effective_settings.otlp_grpc_endpoint
            if effective_settings.enable_trace_export
            else None,
            enable_export=effective_settings.enable_trace_export,
        )
    )

    services = FrontendServices(
        soap_client=soap_client,
        mq_reader=mq_reader,
        recent_reader=recent_reader,
        otel_gateway=otel_gateway,
    )
    owns_runtime = all(
        dependency is None for dependency in (soap_client, mq_reader, recent_reader, otel_gateway)
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        closers: list[Callable[[], Awaitable[None]]] = []
        relay: AsyncTcpRelay | None = None
        try:
            relay = await _start_runtime(services, effective_settings, provider, closers)
            yield
        finally:
            if relay is not None:
                await relay.stop()
            for closer in reversed(closers):
                await closer()
            if owns_provider:
                provider.shutdown()

    app = FastAPI(title="Verteilter Taschenrechner Frontend", lifespan=lifespan)

    if effective_settings.enable_instrumentation and owns_runtime:
        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=provider,
            excluded_urls="/otel/.*,/healthz",
            exclude_spans=_EXCLUDE_SPANS,
        )
        HTTPXClientInstrumentor().instrument(tracer_provider=provider)
        AsyncPGInstrumentor().instrument(tracer_provider=provider)  # pyright: ignore[reportUnknownMemberType]
        RedisInstrumentor().instrument(tracer_provider=provider)  # pyright: ignore[reportUnknownMemberType]

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Leichtgewichtiger Prozess-Liveness-Check ohne Abhängigkeiten."""
        return {"status": "ok"}

    @app.post("/api/calculate", response_model=CalculationRecord)
    async def calculate(payload: CalculateApiRequest) -> CalculationRecord:
        """Führt eine Berechnung über SOAP und den Redis-Stream aus."""
        soap = _require(services.soap_client, "SOAP-Client")
        mq = _require(services.mq_reader, "Redis-Stream-Reader")
        calculation_id = uuid4()
        command = SubmitCalculationCommand(
            calculation_id=calculation_id,
            operand_a=payload.operand_a,
            operator=payload.operator,
            operand_b=payload.operand_b,
        )
        try:
            await soap.submit_calculation(command)
        except SoapClientFaultError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Das Backend hat die Berechnung abgelehnt: {exc}",
            ) from exc
        except (SoapTransportError, SoapEnvelopeError) as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Der SOAP-Aufruf an das Backend ist fehlgeschlagen: {exc}",
            ) from exc

        try:
            return await mq.await_result(
                calculation_id,
                timeout_ms=effective_settings.mq_timeout_ms,
            )
        except BackendComputationError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Die Backend-Berechnung ist fehlgeschlagen: {exc}",
            ) from exc
        except ResultTimeoutError as exc:
            raise HTTPException(
                status_code=504,
                detail="Beim Warten auf das Berechnungsergebnis ist eine Zeitüberschreitung "
                "aufgetreten.",
            ) from exc
        except ResultStreamUnavailableError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Der Redis-Stream ist nicht erreichbar: {exc}",
            ) from exc

    @app.get("/api/history")
    async def get_recent_records() -> dict[str, list[CalculationRecord]]:
        """Liefert die letzten zehn Berechnungen aus PostgreSQL."""
        reader = _require(services.recent_reader, "Historien-Reader")
        records = await reader.fetch_latest_ten()
        return {"items": records[:10]}

    @app.post("/otel/v1/traces")
    async def proxy_otlp_traces(request: Request) -> Response:
        """Leitet einen begrenzten OTLP-HTTP-Payload an den Collector weiter."""
        gateway = _require(services.otel_gateway, "OTel-Gateway")
        content_type = request.headers.get("content-type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type not in _ALLOWED_OTLP_CONTENT_TYPES:
            raise HTTPException(
                status_code=415,
                detail="Nur application/json oder application/x-protobuf werden unterstützt.",
            )
        body = await _read_limited_body(
            request,
            effective_settings.max_otel_payload_bytes,
        )
        try:
            upstream_status = await gateway.forward_traces(body, content_type)
        except OtelGatewayUnavailableError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Der OTel-Collector ist nicht erreichbar: {exc}",
            ) from exc
        return Response(status_code=upstream_status)

    @app.get("/api/health")
    async def health() -> JSONResponse:
        """Prüft DB, Redis und Collector parallel und meldet Readiness-Details."""

        async def db_probe() -> bool:
            """Meldet den Datenbank-Status ohne den Gesamtcheck zu blockieren."""
            return (
                await services.recent_reader.ping() if services.recent_reader is not None else False
            )

        async def mq_probe() -> bool:
            """Meldet den Redis-Status ohne den Gesamtcheck zu blockieren."""
            return await services.mq_reader.ping() if services.mq_reader is not None else False

        async def collector_probe() -> CollectorStatus:
            """Liest den Collector-Status und maskiert Transportfehler."""
            if services.otel_gateway is None:
                return CollectorStatus(healthy=False, accepted_spans=0, failed_spans=0)
            try:
                return await services.otel_gateway.check_collector_status()
            except (httpx.HTTPError, OtelGatewayUnavailableError):
                return CollectorStatus(healthy=False, accepted_spans=0, failed_spans=0)

        db_ok, mq_ok, collector = await asyncio.gather(
            db_probe(),
            mq_probe(),
            collector_probe(),
        )
        payload: dict[str, object] = {
            "status": "ok" if db_ok and mq_ok else "degraded",
            "db": "ok" if db_ok else "down",
            "mq": "ok" if mq_ok else "down",
            "collector_healthy": collector.healthy,
            "accepted_spans": collector.accepted_spans,
            "failed_spans": collector.failed_spans,
        }
        return JSONResponse(
            status_code=200 if db_ok and mq_ok else 503,
            content=payload,
        )

    return app
