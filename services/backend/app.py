#!/usr/bin/env python3
# Linting: ruff check services/backend/app.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""FastAPI-Anwendung des SOAP-1.1-Backends mit WSDL und Async-Worker."""

# pyright: reportMissingTypeStubs=false

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal, cast

import asyncpg
from fastapi import FastAPI, Request
from fastapi.responses import Response
from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Tracer
from pydantic import ValidationError
from redis.asyncio import Redis

from services.backend.config import BackendSettings
from services.backend.mq_publisher import (
    ResultStreamPublisher,
    ResultStreamPublisherProtocol,
)
from services.backend.repository import (
    CalculationRepository,
    CalculationRepositoryProtocol,
)
from services.backend.worker import CalculationWorker, WorkerOverloadedError
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.otel import configure_otel
from services.shared.soap_protocol import (
    SoapClientFaultError,
    SoapEnvelopeError,
    build_soap_fault_xml,
    build_submit_response_xml,
    generate_calculator_wsdl,
    parse_submit_request_xml,
)

_WSDL_MEDIA_TYPE = "text/xml"
_ACCEPTED_STATUS = 202
_FAULT_STATUS = 400
_UNAVAILABLE_STATUS = 503
_MAX_SOAP_BODY_BYTES = 64 * 1024
_EXCLUDE_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]


def _soap_fault_response(
    detail: str,
    status_code: int = _FAULT_STATUS,
    fault_code: str = "soapenv:Client",
) -> Response:
    """Erzeugt eine standardkonforme SOAP-Fault-Antwort.

    Args:
        detail: Deutschsprachige Fehlerbeschreibung.
        status_code: HTTP-Statuscode der Antwort.
        fault_code: SOAP-Fault-Code, z. B. ``soapenv:Client`` oder ``soapenv:Server``.

    Returns:
        ``text/xml``-Antwort mit dem gewünschten SOAP-Fault.
    """
    return Response(
        content=build_soap_fault_xml(fault_code, detail),
        status_code=status_code,
        media_type=_WSDL_MEDIA_TYPE,
    )


def create_backend_app(
    settings: BackendSettings | None = None,
    repository: CalculationRepositoryProtocol | None = None,
    publisher: ResultStreamPublisherProtocol | None = None,
    tracer_provider: TracerProvider | None = None,
) -> FastAPI:
    """Erzeugt die konfigurierte Backend-Anwendung.

    Werden ``repository`` und ``publisher`` nicht übergeben, erzeugt der
    Lifespan echte asyncpg-/Redis-Ressourcen und instrumentiert die Treiber.
    Tests und Integrations-Suiten können Fakes und einen eigenen
    ``TracerProvider`` übergeben, ohne Netzwerkverbindungen zu öffnen.

    Args:
        settings: Optionale Laufzeitkonfiguration; sonst aus der Umgebung.
        repository: Optionale Persistenz-Schnittstelle.
        publisher: Optionale MQ-Schnittstelle.
        tracer_provider: Optionaler TracerProvider; sonst aus der Umgebung.

    Returns:
        Konfigurierte FastAPI-Anwendung mit SOAP-, WSDL- und Health-Endpunkten.
    """
    resolved_settings = settings or BackendSettings.from_env()
    provider = tracer_provider or configure_otel(
        service_name=resolved_settings.service_name,
        otlp_grpc_endpoint=resolved_settings.otlp_grpc_endpoint,
    )
    tracer = provider.get_tracer(__name__)
    worker_tasks: set[asyncio.Task[None]] = set()
    worker: CalculationWorker | None = (
        CalculationWorker(
            repository,
            publisher,
            tracer,
            worker_tasks,
            max_concurrency=resolved_settings.worker_max_concurrency,
            max_pending=resolved_settings.worker_max_pending,
        )
        if repository is not None and publisher is not None
        else None
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
        """Öffnet bei Bedarf echte Ressourcen und fährt Hintergrund-Tasks sauber herunter."""
        current_settings = cast(BackendSettings, application.state.settings)
        pool = cast(asyncpg.Pool | None, application.state.pool)
        redis_client = cast(Redis | None, application.state.redis)
        repository_instance = cast(
            CalculationRepositoryProtocol | None,
            application.state.repository,
        )
        publisher_instance = cast(
            ResultStreamPublisherProtocol | None,
            application.state.publisher,
        )

        if repository_instance is None:
            created_pool = await asyncpg.create_pool(  # pyright: ignore[reportUnknownMemberType]
                host=current_settings.postgres_host,
                port=current_settings.postgres_port,
                user=current_settings.postgres_user,
                password=current_settings.postgres_password,
                database=current_settings.postgres_database,
                min_size=current_settings.postgres_min_pool_size,
                max_size=current_settings.postgres_max_pool_size,
                reset=reset_stateless_pg_connection,
            )
            pool = created_pool
            repository_instance = CalculationRepository(pool)
            application.state.repository = repository_instance
            application.state.pool = pool

        if publisher_instance is None:
            redis_client = Redis(
                host=current_settings.redis_host,
                port=current_settings.redis_port,
                password=current_settings.redis_password or None,
            )
            publisher_instance = ResultStreamPublisher(redis_client)
            application.state.publisher = publisher_instance
            application.state.redis = redis_client

        active_worker = cast(CalculationWorker | None, application.state.worker)
        if active_worker is None:
            active_worker = CalculationWorker(
                repository_instance,
                publisher_instance,
                cast(Tracer, application.state.tracer),
                cast(set[asyncio.Task[None]], application.state.worker_tasks),
                max_concurrency=current_settings.worker_max_concurrency,
                max_pending=current_settings.worker_max_pending,
            )
            application.state.worker = active_worker

        try:
            yield
        finally:
            await active_worker.drain()
            if redis_client is not None:
                await redis_client.aclose()
            if pool is not None:
                await pool.close()

    app = FastAPI(
        title="Verteilter Taschenrechner Backend",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.tracer_provider = provider
    app.state.tracer = tracer
    app.state.repository = repository
    app.state.publisher = publisher
    app.state.pool = None
    app.state.redis = None
    app.state.worker_tasks = worker_tasks
    app.state.worker = worker

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        excluded_urls="/healthz",
        exclude_spans=_EXCLUDE_SPANS,
    )
    if repository is None or publisher is None:
        AsyncPGInstrumentor().instrument(  # pyright: ignore[reportUnknownMemberType]
            tracer_provider=provider
        )
        RedisInstrumentor().instrument(  # pyright: ignore[reportUnknownMemberType]
            tracer_provider=provider
        )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Liefert den leichtgewichtigen Liveness-Status."""
        return {"status": "ok"}

    @app.get("/ws/calculator.wsdl", response_class=Response)
    async def calculator_wsdl() -> Response:
        """Liefert die formale WSDL-1.1-Beschreibung des Calculator-Service."""
        current_settings = cast(BackendSettings, app.state.settings)
        return Response(
            content=generate_calculator_wsdl(current_settings.soap_service_url),
            media_type=_WSDL_MEDIA_TYPE,
        )

    @app.post("/ws/calculator", response_class=Response)
    async def submit_calculation(request: Request) -> Response:
        """Validiert den SOAP-Request und nimmt ihn zur asynchronen Berechnung an."""
        body = await request.body()
        if len(body) > _MAX_SOAP_BODY_BYTES:
            return _soap_fault_response(
                "Der SOAP-Request überschreitet das erlaubte Größenlimit von 64 KiB."
            )
        try:
            command = parse_submit_request_xml(body)
        except (SoapEnvelopeError, SoapClientFaultError, ValidationError) as exc:
            return _soap_fault_response(str(exc))

        active_worker = cast(CalculationWorker | None, app.state.worker)
        if active_worker is None:
            return Response(
                content=build_soap_fault_xml(
                    "soapenv:Server",
                    "Der Berechnungsdienst ist nicht initialisiert.",
                ),
                status_code=_UNAVAILABLE_STATUS,
                media_type=_WSDL_MEDIA_TYPE,
            )

        try:
            active_worker.schedule(command)
        except WorkerOverloadedError as exc:
            return _soap_fault_response(
                str(exc),
                status_code=_UNAVAILABLE_STATUS,
                fault_code="soapenv:Server",
            )
        return Response(
            content=build_submit_response_xml(command.calculation_id),
            status_code=_ACCEPTED_STATUS,
            media_type=_WSDL_MEDIA_TYPE,
        )

    return app
