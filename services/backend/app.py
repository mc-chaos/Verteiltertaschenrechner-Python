#!/usr/bin/env python3
# Linting: ruff check services/backend/app.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""FastAPI-Anwendung des SOAP-1.1-Backends mit WSDL und Async-Worker."""

# pyright: reportMissingTypeStubs=false

import asyncio
import json
import logging
import re
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal, cast

import asyncpg
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import Response
from jwt.algorithms import RSAAlgorithm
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
from services.backend.worker import CalculationWorker, WorkerOverloadedError
from services.shared.bearer_auth import (
    BearerTokenValidator,
    InsufficientScopeError,
    InvalidTokenError,
)
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.migrations import MigrationConnection, ensure_schema
from services.shared.models import Operator
from services.shared.otel import (
    OtelStdlibLoggingHandler,
    configure_otel,
    configure_otel_logs,
    configure_otel_metrics,
)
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
_BACKEND_LOGGER_NAME = "calculator.backend"
_METER_NAME = "calculator.backend"
_OPERATOR_PATTERN = re.compile(rb"<(?:\w+:)?operator>\s*([+\-*/])\s*</(?:\w+:)?operator>")
_BEARER_CHALLENGE = 'Bearer realm="verteilter-taschenrechner", error="invalid_token"'
_UNAUTHORIZED_STATUS = 401
_FORBIDDEN_STATUS = 403
_ALLOWED_ROLES = frozenset({"admin", "user"})
_JWKS_TIMEOUT_SECONDS = 1.0


class _JwksKeyResolver:
    """Lädt öffentliche Signaturschlüssel vom JWKS-Endpunkt des Frontends.

    Die Schlüssel werden im Speicher gehalten. Ist ein ``kid`` unbekannt, wird
    die JWKS genau einmal neu geladen. Netzwerk- und Konfigurationsfehler
    führen zu ``None`` und damit fail-closed zu einer Ablehnung des Tokens.
    """

    def __init__(self, jwks_url: str, *, timeout: float = _JWKS_TIMEOUT_SECONDS) -> None:
        """Speichert URL und Timeout des JWKS-Abrufs.

        Args:
            jwks_url: Vollständige URL des öffentlichen JWKS-Endpunkts.
            timeout: Timeout eines einzelnen Abrufs in Sekunden.
        """
        self._jwks_url = jwks_url
        self._timeout = timeout
        self._keys: dict[str, object] = {}

    def resolve(self, kid: str | None) -> object | None:
        """Liefert den öffentlichen Schlüssel zum ``kid``.

        Args:
            kid: Schlüssel-ID aus dem Token-Header.

        Returns:
            Der Prüfschlüssel oder ``None``, wenn er unbekannt ist oder die
            JWKS nicht geladen werden kann.
        """
        if kid is None:
            return None
        cached = self._keys.get(kid)
        if cached is not None:
            return cached
        try:
            self._reload()
        except Exception:
            # Fail-closed: ein nicht erreichbarer Aussteller macht das Token
            # ungültig, aber nicht den gesamten Dienst unbrauchbar.
            return None
        return self._keys.get(kid)

    def _reload(self) -> None:
        """Lädt die JWKS neu und baut die öffentlichen RSA-Schlüssel auf."""
        response = httpx.get(self._jwks_url, timeout=self._timeout)
        response.raise_for_status()
        payload = cast(dict[str, object], response.json())
        raw_entries = payload.get("keys", [])
        entries = cast(list[object], raw_entries) if isinstance(raw_entries, list) else []
        loaded: dict[str, object] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            jwk = cast(dict[str, object], entry)
            kid = jwk.get("kid")
            if isinstance(kid, str):
                loaded[kid] = RSAAlgorithm.from_jwk(json.dumps(jwk))
        self._keys = loaded


def _ensure_otel_log_handler(logger_provider: LoggerProvider) -> logging.Logger:
    """Hängt den OTel-Bridge-Handler höchstens einmal an den Backend-Logger.

    Args:
        logger_provider: Ziel-Provider für die korrelierten LogRecords.

    Returns:
        Der konfigurierte ``calculator.backend``-Logger.
    """
    logger = logging.getLogger(_BACKEND_LOGGER_NAME)
    existing = next(
        (handler for handler in logger.handlers if isinstance(handler, OtelStdlibLoggingHandler)),
        None,
    )
    if existing is None:
        logger.addHandler(OtelStdlibLoggingHandler(logger_provider))
    else:
        existing.set_logger_provider(logger_provider)
    logger.setLevel(logging.INFO)
    return logger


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

    Returns:
        Konfigurierte FastAPI-Anwendung mit SOAP-, WSDL- und Health-Endpunkten.
    """
    resolved_settings = settings or BackendSettings.from_env()
    resolved_token_validator = (
        token_validator
        if token_validator is not None
        else BearerTokenValidator(
            _JwksKeyResolver(resolved_settings.auth_jwks_url),
            issuer=resolved_settings.auth_issuer,
        )
    )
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
    logger = _ensure_otel_log_handler(resolved_logger_provider)
    meter = resolved_meter_provider.get_meter(_METER_NAME)
    calculations_counter: Counter = meter.create_counter(
        "calculator.backend.calculations",
        unit="1",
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
            meter_provider=resolved_meter_provider,
            logger=logger,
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
        http_client = cast(httpx.AsyncClient | None, application.state.http_client)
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
            http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(connect=0.4, read=0.8, write=0.8, pool=0.4),
            )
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
            active_worker = CalculationWorker(
                repository_instance,
                publisher_instance,
                cast(Tracer, application.state.tracer),
                cast(set[asyncio.Task[None]], application.state.worker_tasks),
                max_concurrency=current_settings.worker_max_concurrency,
                max_pending=current_settings.worker_max_pending,
                meter_provider=resolved_meter_provider,
                logger=cast(logging.Logger, application.state.logger),
                calc_client=calc_client,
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
            if owns_logger_provider:
                resolved_logger_provider.shutdown()
            if owns_meter_provider:
                resolved_meter_provider.shutdown()

    app = FastAPI(
        title="Verteilter Taschenrechner Backend",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.tracer_provider = provider
    app.state.meter_provider = resolved_meter_provider
    app.state.logger_provider = resolved_logger_provider
    app.state.tracer = tracer
    app.state.logger = logger
    app.state.calculations_counter = calculations_counter
    app.state.repository = repository
    app.state.publisher = publisher
    app.state.pool = None
    app.state.redis = None
    app.state.http_client = None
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
        """Prüft Bearer-Token und SOAP-Request und nimmt ihn zur Berechnung an."""
        try:
            identity = resolved_token_validator.validate(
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

        body = await request.body()
        if len(body) > _MAX_SOAP_BODY_BYTES:
            calculations_counter.add(1, {"operator": "unknown", "status": "rejected"})
            logger.warning("SOAP-Request wurde wegen Überschreitung des Größenlimits abgewiesen.")
            return _soap_fault_response(
                "Der SOAP-Request überschreitet das erlaubte Größenlimit von 64 KiB."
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
            active_worker.schedule(command)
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
