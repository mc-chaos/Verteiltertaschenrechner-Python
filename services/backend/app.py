#!/usr/bin/env python3
# Linting: ruff check services/backend/app.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""FastAPI-Anwendung des SOAP-1.1-Backends mit WSDL und Async-Worker."""

# pyright: reportMissingTypeStubs=false

import asyncio
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal, cast

import asyncpg
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import Response
from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.metrics import Counter
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Tracer
from pydantic import ValidationError
from redis.asyncio import Redis

from services.backend.calc_client import HttpCalculationClient
from services.backend.config import BackendSettings
from services.backend.mq_publisher import (
    ResultStreamPublisher,
    ResultStreamPublisherProtocol,
)
from services.backend.repository import (
    CalculationRepository,
    CalculationRepositoryProtocol,
)
from services.backend.token_exchange import TokenExchangeClient, TokenExchangerProtocol
from services.backend.worker import CalculationWorker, WorkerOverloadedError
from services.shared.bearer_auth import (
    BearerTokenValidator,
    InsufficientScopeError,
    InvalidTokenError,
    JwksKeyResolver,
)
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.http_body import (
    BodyLimitExceededError,
    InvalidContentLengthError,
    read_limited_body,
)
from services.shared.migrations import MigrationConnection, ensure_schema
from services.shared.models import Operator
from services.shared.otel import (
    configure_otel,
    configure_otel_logs,
    configure_otel_metrics,
    ensure_otel_log_handler,
)
from services.shared.soap_protocol import (
    SoapClientFaultError,
    SoapEnvelopeError,
    build_soap_fault_xml,
    build_submit_response_xml,
    generate_calculator_wsdl,
    parse_submit_request_xml,
)
from services.shared.version import API_VERSION

_WSDL_MEDIA_TYPE = "text/xml"
_ACCEPTED_STATUS = 202
_FAULT_STATUS = 400
_UNSUPPORTED_MEDIA_TYPE_STATUS = 415
_PAYLOAD_TOO_LARGE_STATUS = 413
_UNAVAILABLE_STATUS = 503
_XML_MEDIA_TYPES = frozenset({"text/xml", "application/soap+xml"})
_OVERLOAD_RETRY_AFTER_SECONDS = 5
_MAX_SOAP_BODY_BYTES = 64 * 1024
_EXCLUDE_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]
_BACKEND_LOGGER_NAME = "calculator.backend"
_METER_NAME = "calculator.backend"
_OPERATOR_PATTERN = re.compile(rb"<(?:\w+:)?operator>\s*([+\-*/])\s*</(?:\w+:)?operator>")
_BEARER_CHALLENGE = 'Bearer realm="verteilter-taschenrechner", error="invalid_token"'
_UNAUTHORIZED_STATUS = 401
_FORBIDDEN_STATUS = 403
_ALLOWED_ROLES = frozenset({"admin", "user"})
_HTTP_TIMEOUT = httpx.Timeout(connect=0.4, read=0.8, write=0.8, pool=0.4)


def _operator_from_body(body: bytes) -> str:
    """Liest den Operator best-effort aus einem abgelehnten SOAP-Body.

    Args:
        body: Rohe XML-Bytes des abgelehnten Requests.

    Returns:
        Der erkannte Operator oder ``"unknown"``.
    """
    match = _OPERATOR_PATTERN.search(body)
    if match is None:
        return "unknown"
    return match.group(1).decode("ascii")


def _soap_fault_response(
    detail: str,
    status_code: int = _FAULT_STATUS,
    fault_code: str = "soapenv:Client",
    headers: dict[str, str] | None = None,
) -> Response:
    """Erzeugt eine standardkonforme SOAP-Fault-Antwort.

    Args:
        detail: Deutschsprachige Fehlerbeschreibung.
        status_code: HTTP-Statuscode der Antwort.
        fault_code: SOAP-Fault-Code, z. B. ``soapenv:Client`` oder ``soapenv:Server``.
        headers: Optionale zusätzliche HTTP-Header.

    Returns:
        ``text/xml``-Antwort mit dem gewünschten SOAP-Fault.
    """
    return Response(
        content=build_soap_fault_xml(fault_code, detail),
        status_code=status_code,
        media_type=_WSDL_MEDIA_TYPE,
        headers=headers,
    )


def create_backend_app(
    settings: BackendSettings | None = None,
    repository: CalculationRepositoryProtocol | None = None,
    publisher: ResultStreamPublisherProtocol | None = None,
    token_validator: BearerTokenValidator | None = None,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    logger_provider: LoggerProvider | None = None,
    token_exchanger: TokenExchangerProtocol | None = None,
) -> FastAPI:
    """Erzeugt die konfigurierte Backend-Anwendung.

    Werden ``repository`` und ``publisher`` nicht übergeben, erzeugt der
    Lifespan echte asyncpg-/Redis-Ressourcen und instrumentiert die Treiber.
    Tests und Integrations-Suiten können Fakes und eigene Provider übergeben,
    ohne Netzwerkverbindungen zu öffnen.

    Args:
        settings: Optionale Laufzeitkonfiguration; sonst aus der Umgebung.
        repository: Optionale Persistenz-Schnittstelle.
        publisher: Optionale MQ-Schnittstelle.
        token_validator: Optionaler Bearer-Token-Validator. Ohne Angabe wird
            ein fail-closed-Validator gegen die konfigurierte JWKS gebaut.
        tracer_provider: Optionaler TracerProvider; sonst aus der Umgebung.
        meter_provider: Optionaler MeterProvider; sonst aus der Umgebung.
        logger_provider: Optionaler LoggerProvider; sonst aus der Umgebung.
        token_exchanger: Optionaler Tausch-Client für das calcops-Token.

    Returns:
        Konfigurierte FastAPI-Anwendung mit SOAP-, WSDL- und Health-Endpunkten.
    """
    resolved_settings = settings or BackendSettings.from_env()
    jwks_resolver: JwksKeyResolver | None = None
    if token_validator is not None:
        resolved_token_validator = token_validator
    else:
        jwks_resolver = JwksKeyResolver(resolved_settings.auth_jwks_url)
        resolved_token_validator = BearerTokenValidator(
            jwks_resolver,
            issuer=resolved_settings.auth_issuer,
        )
    owns_tracer_provider = tracer_provider is None
    provider = tracer_provider or configure_otel(
        service_name=resolved_settings.service_name,
        otlp_grpc_endpoint=resolved_settings.otlp_grpc_endpoint,
    )
    owns_meter_provider = meter_provider is None
    resolved_meter_provider = meter_provider or configure_otel_metrics(
        service_name=resolved_settings.service_name,
        otlp_grpc_endpoint=resolved_settings.otlp_grpc_endpoint,
    )
    owns_logger_provider = logger_provider is None
    resolved_logger_provider = logger_provider or configure_otel_logs(
        service_name=resolved_settings.service_name,
        otlp_grpc_endpoint=resolved_settings.otlp_grpc_endpoint,
    )
    logger = ensure_otel_log_handler(_BACKEND_LOGGER_NAME, resolved_logger_provider)
    meter = resolved_meter_provider.get_meter(_METER_NAME)
    calculations_counter: Counter = meter.create_counter(
        "calculator.backend.calculations",
        unit="1",
    )
    tracer = provider.get_tracer(__name__)
    worker_tasks: set[asyncio.Task[None]] = set()
    eager_http_client: httpx.AsyncClient | None = None
    if token_exchanger is None and repository is not None and publisher is not None:
        eager_http_client = httpx.AsyncClient(timeout=_HTTP_TIMEOUT)
        token_exchanger = TokenExchangeClient.from_settings(
            resolved_settings, client=eager_http_client
        )
    worker: CalculationWorker | None = (
        CalculationWorker.from_settings(
            resolved_settings,
            repository,
            publisher,
            tracer,
            worker_tasks,
            meter_provider=resolved_meter_provider,
            calculations_counter=calculations_counter,
            logger=logger,
            token_exchanger=token_exchanger,
        )
        if repository is not None and publisher is not None
        else None
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
        """Öffnet bei Bedarf echte Ressourcen und fährt Tasks sowie eigene Provider herunter."""
        current_settings = cast(BackendSettings, application.state.settings)
        if jwks_resolver is not None and not await jwks_resolver.preload():
            logger.warning(
                "JWKS konnte beim Start nicht geladen werden; Tokens bleiben fail-closed."
            )
        pool = cast(asyncpg.Pool | None, application.state.pool)
        redis_client = cast(Redis | None, application.state.redis)
        http_client: httpx.AsyncClient | None = eager_http_client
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
            if hasattr(pool, "acquire"):
                async with pool.acquire() as connection:  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                    await ensure_schema(cast(MigrationConnection, connection))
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
            if http_client is None:
                http_client = httpx.AsyncClient(timeout=_HTTP_TIMEOUT)
            endpoints: dict[Operator, str] = {
                "+": current_settings.calc_service_add_url,
                "-": current_settings.calc_service_sub_url,
                "*": current_settings.calc_service_mul_url,
                "/": current_settings.calc_service_div_url,
            }
            calc_client = HttpCalculationClient(
                http_client,
                endpoints,
                max_attempts=current_settings.calc_client_max_attempts,
            )
            active_worker = CalculationWorker.from_settings(
                current_settings,
                repository_instance,
                publisher_instance,
                cast(Tracer, application.state.tracer),
                cast(set[asyncio.Task[None]], application.state.worker_tasks),
                meter_provider=resolved_meter_provider,
                calculations_counter=calculations_counter,
                logger=cast(logging.Logger, application.state.logger),
                calc_client=calc_client,
                token_exchanger=(
                    token_exchanger
                    if token_exchanger is not None
                    else TokenExchangeClient.from_settings(current_settings, client=http_client)
                ),
            )
            application.state.worker = active_worker

        try:
            yield
        finally:
            await active_worker.drain()
            if http_client is not None:
                await http_client.aclose()
            if redis_client is not None:
                await redis_client.aclose()
            if pool is not None:
                await pool.close()
            if owns_tracer_provider:
                provider.shutdown()
            if owns_logger_provider:
                resolved_logger_provider.shutdown()
            if owns_meter_provider:
                resolved_meter_provider.shutdown()

    app = FastAPI(
        title="Verteilter Taschenrechner Backend",
        version=API_VERSION,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.tracer_provider = provider
    app.state.meter_provider = resolved_meter_provider
    app.state.logger_provider = resolved_logger_provider
    app.state.tracer = tracer
    app.state.logger = logger
    app.state.repository = repository
    app.state.publisher = publisher
    app.state.pool = None
    app.state.redis = None
    app.state.worker_tasks = worker_tasks
    app.state.worker = worker

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        meter_provider=resolved_meter_provider,
        excluded_urls="/healthz",
        exclude_spans=_EXCLUDE_SPANS,
    )
    HTTPXClientInstrumentor().instrument(  # pyright: ignore[reportUnknownMemberType]
        tracer_provider=provider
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
        """Prüft Bearer-Token, Content-Type und SOAP-Request und nimmt ihn zur Berechnung an.

        Ist die Warteschlange des Workers überlastet, antwortet das Backend mit
        einem 503-Fault und dem Header ``Retry-After`` (Sekunden), damit das
        Frontend die Wartezeit nicht selbst erfinden muss.

        Ein gesetzter, aber nicht XML-fähiger ``Content-Type`` wird vor dem
        Parsen des Bodys mit einem 415-Client-Fault abgewiesen; fehlt der Header,
        bleibt der Endpunkt tolerant.
        """
        try:
            identity = await resolved_token_validator.validate(
                request.headers.get("authorization"),
                audience="backend",
            )
        except InvalidTokenError as exc:
            calculations_counter.add(1, {"operator": "unknown", "status": "rejected"})
            logger.warning("SOAP-Request ohne gültiges Bearer-Token abgewiesen: %s", exc)
            return _soap_fault_response(
                "Das Bearer-Token fehlt oder ist ungültig.",
                status_code=_UNAUTHORIZED_STATUS,
                headers={"WWW-Authenticate": _BEARER_CHALLENGE},
            )
        except InsufficientScopeError as exc:
            calculations_counter.add(1, {"operator": "unknown", "status": "rejected"})
            logger.warning("SOAP-Request mit unzureichendem Scope abgewiesen: %s", exc)
            return _soap_fault_response(str(exc), status_code=_FORBIDDEN_STATUS)
        if identity.role not in _ALLOWED_ROLES:
            calculations_counter.add(1, {"operator": "unknown", "status": "rejected"})
            logger.warning(
                "SOAP-Request mit nicht berechtigter Rolle abgewiesen: role=%s",
                identity.role,
            )
            return _soap_fault_response(
                "Die Rolle des Bearer-Tokens ist für diesen Dienst nicht berechtigt.",
                status_code=_FORBIDDEN_STATUS,
            )

        content_type = request.headers.get("content-type")
        if content_type is not None:
            media_type = content_type.split(";", 1)[0].strip().lower()
            if media_type not in _XML_MEDIA_TYPES:
                calculations_counter.add(1, {"operator": "unknown", "status": "rejected"})
                logger.warning(
                    "SOAP-Request mit nicht unterstütztem Content-Type abgewiesen: %s",
                    content_type,
                )
                return _soap_fault_response(
                    "Der Content-Type wird nicht unterstützt; erwartet wird XML.",
                    status_code=_UNSUPPORTED_MEDIA_TYPE_STATUS,
                )

        try:
            body = await read_limited_body(request, _MAX_SOAP_BODY_BYTES)
        except InvalidContentLengthError:
            calculations_counter.add(1, {"operator": "unknown", "status": "rejected"})
            logger.warning("SOAP-Request mit ungültigem Content-Length-Header abgewiesen.")
            return _soap_fault_response("Der Content-Length-Header ist ungültig.")
        except BodyLimitExceededError:
            calculations_counter.add(1, {"operator": "unknown", "status": "rejected"})
            logger.warning("SOAP-Request wurde wegen Überschreitung des Größenlimits abgewiesen.")
            return _soap_fault_response(
                "Der SOAP-Request überschreitet das erlaubte Größenlimit von 64 KiB.",
                status_code=_PAYLOAD_TOO_LARGE_STATUS,
            )
        try:
            command = parse_submit_request_xml(body)
        except (SoapEnvelopeError, SoapClientFaultError, ValidationError) as exc:
            calculations_counter.add(
                1,
                {"operator": _operator_from_body(body), "status": "rejected"},
            )
            logger.warning("SOAP-Request wurde abgewiesen: %s", exc)
            return _soap_fault_response(str(exc))

        command = command.model_copy(
            update={"owner_sub": identity.subject, "owner_name": identity.name}
        )

        active_worker = cast(CalculationWorker | None, app.state.worker)
        if active_worker is None:
            calculations_counter.add(
                1,
                {"operator": command.operator, "status": "rejected"},
            )
            logger.warning("SOAP-Request wurde abgewiesen: Worker nicht initialisiert.")
            return Response(
                content=build_soap_fault_xml(
                    "soapenv:Server",
                    "Der Berechnungsdienst ist nicht initialisiert.",
                ),
                status_code=_UNAVAILABLE_STATUS,
                media_type=_WSDL_MEDIA_TYPE,
            )

        try:
            authorization = request.headers.get("authorization", "")
            subject_token = (
                authorization[len("Bearer ") :].strip()
                if authorization.startswith("Bearer ")
                else None
            )
            active_worker.schedule(command, subject_token=subject_token)
        except WorkerOverloadedError as exc:
            calculations_counter.add(
                1,
                {"operator": command.operator, "status": "rejected"},
            )
            logger.warning("SOAP-Request wurde abgewiesen: %s", exc)
            return _soap_fault_response(
                str(exc),
                status_code=_UNAVAILABLE_STATUS,
                fault_code="soapenv:Server",
                headers={"Retry-After": str(_OVERLOAD_RETRY_AFTER_SECONDS)},
            )
        logger.info(
            "SOAP-Berechnung angenommen: operator=%s calculation_id=%s",
            command.operator,
            command.calculation_id,
        )
        return Response(
            content=build_submit_response_xml(command.calculation_id),
            status_code=_ACCEPTED_STATUS,
            media_type=_WSDL_MEDIA_TYPE,
        )

    return app
