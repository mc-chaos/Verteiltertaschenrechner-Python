#!/usr/bin/env python3
# Linting: ruff check services/backend/app.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""FastAPI-Anwendung des gRPC-Backends mit HTTP-Health-Endpunkt und Async-Worker."""

# pyright: reportMissingTypeStubs=false

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal, cast

import asyncpg
import grpc
import httpx
from fastapi import FastAPI
from google.rpc import error_details_pb2, status_pb2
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
from services.shared.migrations import MigrationConnection, ensure_schema
from services.shared.models import Operator, SubmitCalculationCommand
from services.shared.otel import (
    configure_otel,
    configure_otel_logs,
    configure_otel_metrics,
    ensure_otel_log_handler,
)
from services.shared.proto import calculator_pb2, calculator_pb2_grpc
from services.shared.version import API_VERSION

_ACCEPTED_STATUS = "accepted"
_OVERLOAD_RETRY_AFTER_SECONDS = 5
_EXCLUDE_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]
_BACKEND_LOGGER_NAME = "calculator.backend"
_METER_NAME = "calculator.backend"
_ALLOWED_ROLES = frozenset({"admin", "user"})
_GRPC_HOST = "0.0.0.0"
_GRPC_GRACE_SECONDS = 5.0
_HTTP_TIMEOUT = httpx.Timeout(connect=0.4, read=0.8, write=0.8, pool=0.4)
_ServicerContext = grpc.aio.ServicerContext[
    calculator_pb2.SubmitCalculationRequest,
    calculator_pb2.SubmitCalculationResponse,
]


class CalculatorServicer(calculator_pb2_grpc.CalculatorServiceServicer):  # type: ignore[misc]
    """gRPC-Servicer, der Berechnungen prüft und an den Worker übergibt."""

    def __init__(
        self,
        application: FastAPI,
        token_validator: BearerTokenValidator,
        logger: logging.Logger,
        calculations_counter: Counter,
    ) -> None:
        """Speichert Anwendung, Token-Validator, Logger und Metrik-Zähler.

        Args:
            application: Laufende FastAPI-Anwendung mit Worker und Einstellungen.
            token_validator: Validator für das Bearer-Token aus der Metadata.
            logger: Logger des Backends.
            calculations_counter: Zähler für angenommene und abgelehnte Aufträge.
        """
        self._application = application
        self._token_validator = token_validator
        self._logger = logger
        self._calculations_counter = calculations_counter

    async def SubmitCalculation(  # noqa: N802
        self,
        request: calculator_pb2.SubmitCalculationRequest,
        context: _ServicerContext,
    ) -> calculator_pb2.SubmitCalculationResponse:
        """Validiert Token und Request und übergibt den Auftrag an den Worker.

        Args:
            request: gRPC-Request mit UUID, Operanden und Operator als Strings.
            context: gRPC-Kontext für Fehlercodes, Details und Metadata.

        Returns:
            Bestätigung mit Berechnungs-ID und Status ``accepted``.
        """
        authorization = self._authorization(context)
        try:
            identity = await self._token_validator.validate(
                authorization,
                audience="backend",
            )
        except InvalidTokenError as exc:
            self._reject("unknown")
            self._logger.warning("gRPC-Request ohne gültiges Bearer-Token abgewiesen: %s", exc)
            context.set_code(grpc.StatusCode.UNAUTHENTICATED)
            context.set_details("Das Bearer-Token fehlt oder ist ungültig.")
            return calculator_pb2.SubmitCalculationResponse()
        except InsufficientScopeError as exc:
            self._reject("unknown")
            self._logger.warning("gRPC-Request mit unzureichendem Scope abgewiesen: %s", exc)
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(str(exc))
            return calculator_pb2.SubmitCalculationResponse()
        if identity.role not in _ALLOWED_ROLES:
            self._reject("unknown")
            self._logger.warning(
                "gRPC-Request mit nicht berechtigter Rolle abgewiesen: role=%s",
                identity.role,
            )
            context.set_code(grpc.StatusCode.PERMISSION_DENIED)
            context.set_details(
                "Die Rolle des Bearer-Tokens ist für diesen Dienst nicht berechtigt."
            )
            return calculator_pb2.SubmitCalculationResponse()

        try:
            command = SubmitCalculationCommand(
                calculation_id=request.calculation_id,
                operand_a=request.operand_a,
                operator=request.operator,
                operand_b=request.operand_b,
                owner_sub=identity.subject,
                owner_name=identity.name,
            )
        except ValidationError as exc:
            self._reject(request.operator)
            self._logger.warning("gRPC-Request wurde abgewiesen: %s", exc)
            context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
            context.set_details(str(exc))
            return calculator_pb2.SubmitCalculationResponse()

        active_worker = cast(CalculationWorker | None, self._application.state.worker)
        if active_worker is None:
            self._reject(command.operator)
            self._logger.warning("gRPC-Request wurde abgewiesen: Worker nicht initialisiert.")
            self._set_unavailable(context, "Der Berechnungsdienst ist nicht initialisiert.")
            return calculator_pb2.SubmitCalculationResponse()

        try:
            active_worker.schedule(
                command,
                subject_token=self._subject_token(authorization),
            )
        except WorkerOverloadedError as exc:
            self._reject(command.operator)
            self._logger.warning("gRPC-Request wurde abgewiesen: %s", exc)
            self._set_unavailable(context, str(exc))
            return calculator_pb2.SubmitCalculationResponse()

        self._logger.info(
            "gRPC-Berechnung angenommen: operator=%s calculation_id=%s",
            command.operator,
            command.calculation_id,
        )
        return calculator_pb2.SubmitCalculationResponse(
            calculation_id=str(command.calculation_id),
            status=_ACCEPTED_STATUS,
        )

    def _reject(self, operator: str) -> None:
        """Zählt einen abgelehnten Auftrag als Metrik.

        Args:
            operator: Erkannter Operator oder ``unknown``.
        """
        self._calculations_counter.add(1, {"operator": operator, "status": "rejected"})

    @staticmethod
    def _authorization(context: _ServicerContext) -> str | None:
        """Liest den Authorization-Wert aus der gRPC-Metadata.

        Args:
            context: gRPC-Kontext des Aufrufs.

        Returns:
            Der Header-Wert oder ``None``, wenn er fehlt.
        """
        for key, value in context.invocation_metadata() or ():
            if key.lower() == "authorization":
                if isinstance(value, bytes):
                    return value.decode("latin-1")
                return value
        return None

    @staticmethod
    def _subject_token(authorization: str | None) -> str | None:
        """Schneidet das Bearer-Präfix vom Authorization-Wert ab.

        Args:
            authorization: Vollständiger Authorization-Wert.

        Returns:
            Das eigentliche Token oder ``None``.
        """
        if authorization is None or not authorization.startswith("Bearer "):
            return None
        token = authorization[len("Bearer ") :].strip()
        return token or None

    @staticmethod
    def _set_unavailable(context: _ServicerContext, detail: str) -> None:
        """Setzt ``UNAVAILABLE`` mit einer ``RetryInfo``-Detail von fünf Sekunden.

        Args:
            context: gRPC-Kontext des Aufrufs.
            detail: Deutschsprachige Fehlerbeschreibung.
        """
        context.set_code(grpc.StatusCode.UNAVAILABLE)
        context.set_details(detail)
        status = status_pb2.Status(
            code=grpc.StatusCode.UNAVAILABLE.value[0],
            message=detail,
        )
        status.details.add().Pack(
            error_details_pb2.RetryInfo(
                retry_delay=timedelta(seconds=_OVERLOAD_RETRY_AFTER_SECONDS)
            )
        )
        context.set_trailing_metadata((("grpc-status-details-bin", status.SerializeToString()),))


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
        Konfigurierte FastAPI-Anwendung mit gRPC-Service und Health-Endpunkt.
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

        grpc_server = grpc.aio.server()
        calculator_pb2_grpc.add_CalculatorServiceServicer_to_server(  # pyright: ignore[reportUnknownMemberType]
            CalculatorServicer(
                application,
                resolved_token_validator,
                logger,
                calculations_counter,
            ),
            grpc_server,
        )
        bound_port = grpc_server.add_insecure_port(f"{_GRPC_HOST}:{current_settings.grpc_port}")
        if bound_port == 0:
            raise RuntimeError(
                f"Der gRPC-Port {current_settings.grpc_port} konnte nicht gebunden werden."
            )
        await grpc_server.start()
        logger.info("gRPC-Server gestartet auf Port %s.", bound_port)

        try:
            yield
        finally:
            await grpc_server.stop(_GRPC_GRACE_SECONDS)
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

    return app
