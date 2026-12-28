#!/usr/bin/env python3
# Linting: ruff check services/backend/app.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, grpcio

"""FastAPI-Anwendung und gRPC-Servicer des Backends.

Das Modul baut die Backend-Anwendung: einen gRPC-Server für
``CalculatorService.SubmitCalculation`` sowie einen HTTP-Health-Endpunkt
``GET /healthz``. Der gRPC-Auftrag wird validiert, authentifiziert und an den
Worker übergeben; die Antwort bestätigt die Annahme asynchron.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any, Literal, Protocol, cast

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import grpc
import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from google.rpc import error_details_pb2, status_pb2  # pyright: ignore[reportMissingTypeStubs]
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.metrics import Counter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Tracer
from pydantic import ValidationError

from services.backend.auth import (
    AuthValidatorProtocol,
    InvalidTokenError,
    JwksAuthValidator,
    JwksFetcher,
    PermissionDeniedError,
)
from services.backend.calc_client import CalculationClientProtocol, HttpCalculationClient
from services.backend.config import BackendSettings
from services.backend.mq_publisher import (
    RedisClient,
    ResultStreamPublisher,
    ResultStreamPublisherProtocol,
)
from services.backend.repository import (
    CalculationRepository,
    CalculationRepositoryProtocol,
    DatabasePool,
)
from services.backend.telemetry import activate_httpx_instrumentation, create_backend_telemetry
from services.backend.worker import (
    CalculationWorker,
    CalculationWorkerProtocol,
    WorkerOverloadedError,
)
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.migrations import MigrationConnection, apply_migrations
from services.shared.models import SubmitCalculationCommand
from services.shared.proto import calculator_pb2, calculator_pb2_grpc

_EXCLUDED_ASGI_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]


class SubmitCalculationRequestMessage(Protocol):
    """Typschnittstelle der dynamisch gebauten ``SubmitCalculationRequest``-Klasse.

    Die protobuf-Klasse entsteht erst zur Laufzeit im generierten Modul und ist
    für pyright statisch nicht sichtbar (``calculator_pb2.py`` ist ausgenommen).
    Dieses Protokoll legt die Felder fest, die der Servicer aus dem Request
    liest.

    Attributes:
        calculation_id: Die UUID des Auftrags als String.
        operand_a: Erster Operand als String.
        operator: Der Operator als String.
        operand_b: Zweiter Operand als String.
    """

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str


class SubmitCalculationResponseMessage(Protocol):
    """Typschnittstelle der dynamisch gebauten ``SubmitCalculationResponse``-Klasse.

    Die protobuf-Klasse entsteht erst zur Laufzeit im generierten Modul und ist
    für pyright statisch nicht sichtbar. Dieses Protokoll legt die Felder fest,
    die der Servicer in die Antwort schreibt.

    Attributes:
        calculation_id: Die UUID des Auftrags als String.
        status: Der Status; bei Annahme ``accepted``.
    """

    calculation_id: str
    status: str


class BackendHealthProbe(Protocol):
    """Vertrag für die Zustandsprüfung der abhängigen Dienste."""

    async def check_database(self) -> bool:
        """Prüft, ob die PostgreSQL-Datenbank erreichbar ist.

        Returns:
            ``True``, wenn die Datenbank erreichbar ist, sonst ``False``.
        """
        ...

    async def check_mq(self) -> bool:
        """Prüft, ob der MQ (Redis) erreichbar ist.

        Returns:
            ``True``, wenn der MQ erreichbar ist, sonst ``False``.
        """
        ...


class _DefaultHealthProbe:
    """Standard-Zustandsprüfung über Pool und Redis-Client."""

    def __init__(self, pool: DatabasePool, redis_client: aioredis.Redis) -> None:
        """Initialisiert die Probe mit Pool und Redis-Client.

        Args:
            pool: Der ``asyncpg``-Connection-Pool der Datenbank.
            redis_client: Der Redis-Client des MQ.
        """
        self._pool = pool
        self._redis_client = redis_client

    async def check_database(self) -> bool:
        """Prüft die Datenbank mit einem ``SELECT 1``.

        Returns:
            ``True`` bei Erfolg, ``False`` bei jeder Ausnahme.
        """
        try:
            async with self._pool.acquire() as connection:
                await connection.fetchval("SELECT 1")
            return True
        except Exception:
            return False

    async def check_mq(self) -> bool:
        """Prüft den MQ mit einem Redis-``PING``.

        Returns:
            ``True`` bei Erfolg, ``False`` bei jeder Ausnahme.
        """
        try:
            await self._redis_client.ping()  # pyright: ignore[reportUnknownMemberType]
            return True
        except Exception:
            return False


class CalculatorServicer(calculator_pb2_grpc.CalculatorServiceServicer):
    """gRPC-Servicer für ``CalculatorService.SubmitCalculation``.

    Validiert den Auftrag über ``SubmitCalculationCommand``, authentifiziert
    die Metadata ``authorization`` und übergibt den Auftrag an den Worker.

    Attributes:
        worker: Der Worker, an den validierte Aufträge übergeben werden.
        auth_validator: Validator für das ``authorization``-Metadata.
        tracer: Optionaler Tracer für den ``calculator.dispatch``-Span.
        logger: Optionaler Logger.
        calculations_counter: Optionaler Zähler
            ``calculator.backend.calculations``.

    Beispiel:
        >>> servicer = CalculatorServicer(worker=worker, auth_validator=validator)
    """

    def __init__(
        self,
        worker: CalculationWorkerProtocol,
        auth_validator: AuthValidatorProtocol,
        *,
        tracer: Tracer | None = None,
        logger: logging.Logger | None = None,
        calculations_counter: Counter | None = None,
    ) -> None:
        """Initialisiert den Servicer mit Worker und Authentifizierung.

        Args:
            worker: Der Worker, an den validierte Aufträge übergeben werden.
            auth_validator: Validator für das ``authorization``-Metadata.
            tracer: Optionaler Tracer für den ``calculator.dispatch``-Span.
            logger: Optionaler Logger.
            calculations_counter: Optionaler Zähler
                ``calculator.backend.calculations``.
        """
        self._worker = worker
        self._auth_validator = auth_validator
        self._tracer = tracer
        self._logger = logger
        self._calculations_counter = calculations_counter

    async def SubmitCalculation(  # noqa: N802
        self,
        request: SubmitCalculationRequestMessage,
        context: grpc.aio.ServicerContext[
            SubmitCalculationRequestMessage,
            SubmitCalculationResponseMessage,
        ],
    ) -> SubmitCalculationResponseMessage:
        """Nimmt einen Berechnungsauftrag entgegen und plant ihn ein.

        Der ``authorization``-Wert wird aus ``context.invocation_metadata()``
        gelesen (Schlüssel case-insensitiv, Bytes als latin-1) und über den
        Validator geprüft. Ungültige Aufträge führen zu ``INVALID_ARGUMENT``,
        fehlende Token zu ``UNAUTHENTICATED``, unzureichende Rollen zu
        ``PERMISSION_DENIED`` und Überlast zu ``UNAVAILABLE`` mit einer
        ``RetryInfo`` von fünf Sekunden.

        Args:
            request: Der eingehende gRPC-Request.
            context: Der gRPC-Servicer-Kontext.

        Returns:
            Die Antwort mit ``calculation_id`` und ``status="accepted"``.
        """
        authorization = _lese_authorization(context)
        try:
            identity = await self._auth_validator.validate(authorization, audience="backend")
        except InvalidTokenError as error:
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, str(error))
        except PermissionDeniedError as error:
            await context.abort(grpc.StatusCode.PERMISSION_DENIED, str(error))

        try:
            command = SubmitCalculationCommand(
                **cast(
                    "dict[str, Any]",
                    {
                        "calculation_id": request.calculation_id,
                        "operand_a": request.operand_a,
                        "operator": request.operator,
                        "operand_b": request.operand_b,
                    },
                )
            )
        except ValidationError as error:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))

        try:
            self._worker.schedule(command, identity.subject, identity.name)
        except WorkerOverloadedError as error:
            detail = str(error)
            status = _baue_unavailable_status(detail)
            context.set_trailing_metadata((("grpc-status-details-bin", status),))
            await context.abort(grpc.StatusCode.UNAVAILABLE, detail)
        except Exception:
            await context.abort(grpc.StatusCode.INTERNAL, "Interner Serverfehler.")

        return _baue_antwort(command)


def _lese_authorization(
    context: grpc.aio.ServicerContext[
        SubmitCalculationRequestMessage, SubmitCalculationResponseMessage
    ],
) -> str | None:
    """Liest den ``authorization``-Eintrag aus der gRPC-Invocation-Metadata.

    Args:
        context: Der gRPC-Servicer-Kontext.

    Returns:
        Der Wert des Eintrags (Bytes als latin-1 dekodiert) oder ``None``,
        wenn er fehlt.
    """
    metadata = context.invocation_metadata()
    if metadata is None:
        return None
    for key, value in metadata:
        if key.lower() == "authorization":
            if isinstance(value, bytes):
                return value.decode("latin-1")
            return value
    return None


def _baue_antwort(command: SubmitCalculationCommand) -> SubmitCalculationResponseMessage:
    """Baut die Erfolgsantwort mit ``calculation_id`` und ``status="accepted"``.

    Args:
        command: Der validierte Berechnungsauftrag.

    Returns:
        Die dynamisch gebaute Proto-Antwort.
    """
    klasse = cast(
        "type[SubmitCalculationResponseMessage]",
        calculator_pb2.SubmitCalculationResponse,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    antwort = klasse()
    antwort.calculation_id = str(command.calculation_id)
    antwort.status = "accepted"
    return antwort


def _baue_unavailable_status(detail: str) -> bytes:
    """Serialisiert einen UNAVAILABLE-Status mit RetryInfo von fünf Sekunden.

    Args:
        detail: Die deutsche Detailmeldung.

    Returns:
        Die serialisierten ``grpc-status-details-bin``-Bytes.
    """
    status = status_pb2.Status(
        code=grpc.StatusCode.UNAVAILABLE.value[0],
        message=detail,
    )
    status.details.add().Pack(  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
        error_details_pb2.RetryInfo(retry_delay=timedelta(seconds=5))
    )
    return status.SerializeToString()


async def _probe_sicher(pruefung: Awaitable[bool]) -> bool:
    """Führt eine Zustandsprüfung aus und bildet Ausnahmen auf ``False`` ab.

    Args:
        pruefung: Die auszuführende Prüf-Coroutine.

    Returns:
        ``True`` bei Erfolg, ``False`` bei jeder Ausnahme.
    """
    try:
        return await pruefung
    except Exception:
        return False


async def _erstelle_pool(settings: BackendSettings) -> asyncpg.Pool:
    """Baut den ``asyncpg``-Pool aus den Backend-Einstellungen."""
    pg_pw = settings.postgres_password
    return await asyncpg.create_pool(  # pyright: ignore[reportUnknownMemberType]
        host=settings.postgres_host,
        port=settings.postgres_port,
        user=settings.postgres_user,
        password=pg_pw,
        database=settings.postgres_database,
        min_size=settings.postgres_min_pool_size,
        max_size=settings.postgres_max_pool_size,
        reset=reset_stateless_pg_connection,
    )


def _erstelle_redis(settings: BackendSettings) -> aioredis.Redis:
    """Baut den Redis-Client aus den Backend-Einstellungen."""
    mq_pw = settings.redis_password or None
    return aioredis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        password=mq_pw,
    )


def create_backend_app(
    settings: BackendSettings | None = None,
    *,
    repository: CalculationRepositoryProtocol | None = None,
    publisher: ResultStreamPublisherProtocol | None = None,
    calc_client: CalculationClientProtocol | None = None,
    auth_validator: AuthValidatorProtocol | None = None,
    worker: CalculationWorkerProtocol | None = None,
    health_probe: BackendHealthProbe | None = None,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    http_client: httpx.AsyncClient | None = None,
    logger: logging.Logger | None = None,
    jwks_fetcher: JwksFetcher | None = None,
) -> FastAPI:
    """Baut die FastAPI-App samt gRPC-Server und Health-Endpunkt.

    Die App stellt ``GET /healthz`` bereit, das Datenbank und MQ parallel
    prüft (``200`` bei beiden ``ok``, sonst ``503`` mit ``degraded``). Der
    Lifespan startet den ``grpc.aio.server()`` auf ``0.0.0.0:<grpc_port>``,
    registriert den Servicer und beendet ihn beim Shutdown nach ``drain()``.
    Fehlende Abhängigkeiten werden aus ``settings`` aufgebaut; injizierte
    Ressourcen werden beim Shutdown nicht geschlossen. Ohne injizierten
    ``auth_validator`` wird ein ``JwksAuthValidator`` gegen
    ``auth_jwks_url``/``auth_issuer`` aus den Einstellungen aufgebaut
    (fail-closed); der Lifespan lädt dessen JWKS optional best-effort vor,
    ohne den Start bei Fehlern abzubrechen.

    Args:
        settings: Die Prozesskonfiguration; ohne Angabe aus der Umgebung.
        repository: Optional injiziertes Repository.
        publisher: Optional injizierter MQ-Publisher.
        calc_client: Optional injizierter calcops-Client.
        auth_validator: Optional injizierter Auth-Validator.
        worker: Optional injizierter Worker.
        health_probe: Optional injizierte Zustandsprüfung.
        tracer_provider: Optional injizierter ``TracerProvider``.
        meter_provider: Optional injizierter ``MeterProvider``.
        http_client: Optional injizierter ``httpx.AsyncClient``.
        logger: Optional injizierter Logger.
        jwks_fetcher: Optional injizierte JWKS-Abrufquelle für den
            Standard-``JwksAuthValidator``.

    Returns:
        Die konfigurierte ``FastAPI``-Anwendung.
    """
    resolved_settings = settings or BackendSettings.from_env()
    resolved_logger = logger or logging.getLogger(__name__)
    resolved_auth = auth_validator or JwksAuthValidator(
        resolved_settings.auth_jwks_url,
        resolved_settings.auth_issuer,
        fetcher=jwks_fetcher,
    )
    own_tracer = tracer_provider is None
    own_meter = meter_provider is None
    telemetry = create_backend_telemetry(
        resolved_settings,
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
    )
    activate_httpx_instrumentation(telemetry.tracer_provider)

    probe_slot: list[BackendHealthProbe | None] = [health_probe]

    @asynccontextmanager
    async def _lifespan(_: FastAPI) -> AsyncGenerator[None]:
        effective_repository = repository
        effective_publisher = publisher
        effective_calc_client = calc_client
        effective_worker = worker
        effective_health_probe = health_probe
        client: httpx.AsyncClient | None = None
        pool: asyncpg.Pool | None = None
        redis_client: aioredis.Redis | None = None

        if effective_repository is None or effective_health_probe is None:
            pool = await _erstelle_pool(resolved_settings)
        if effective_publisher is None or effective_health_probe is None:
            redis_client = _erstelle_redis(resolved_settings)

        if effective_repository is None:
            assert pool is not None
            async with pool.acquire() as connection:  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                await apply_migrations(cast("MigrationConnection", connection))
            effective_repository = CalculationRepository(cast("DatabasePool", pool))
        if effective_publisher is None:
            assert redis_client is not None
            effective_publisher = ResultStreamPublisher(cast("RedisClient", redis_client))
        if effective_calc_client is None:
            client = httpx.AsyncClient()
            effective_calc_client = HttpCalculationClient(
                client,
                resolved_settings.calc_dispatch.endpoints,
                max_attempts=resolved_settings.calc_dispatch.max_attempts,
            )
        if effective_worker is None:
            effective_worker = CalculationWorker(
                effective_repository,
                effective_publisher,
                effective_calc_client,
                tracer=telemetry.tracer,
                max_concurrency=resolved_settings.worker_max_concurrency,
                max_pending=resolved_settings.worker_max_pending,
                calculations_counter=telemetry.calculations_counter,
                compute_duration=telemetry.compute_duration,
                logger=resolved_logger,
            )
        if effective_health_probe is None:
            assert pool is not None and redis_client is not None
            effective_health_probe = _DefaultHealthProbe(cast("DatabasePool", pool), redis_client)
        probe_slot[0] = effective_health_probe

        if isinstance(resolved_auth, JwksAuthValidator):
            try:
                await resolved_auth.preload()
            except Exception:
                resolved_logger.warning(
                    "Best-effort-JWKS-Preload ist fehlgeschlagen; der Start wird fortgesetzt."
                )

        servicer = CalculatorServicer(
            effective_worker,
            resolved_auth,
            tracer=telemetry.tracer,
            logger=resolved_logger,
            calculations_counter=telemetry.calculations_counter,
        )
        grpc_server = grpc.aio.server()
        calculator_pb2_grpc.add_CalculatorServiceServicer_to_server(  # pyright: ignore[reportUnknownMemberType]
            servicer, grpc_server
        )
        bound = grpc_server.add_insecure_port(f"0.0.0.0:{resolved_settings.grpc_port}")
        if bound == 0:
            raise RuntimeError(
                f"Der gRPC-Server konnte nicht an Port {resolved_settings.grpc_port} gebunden werden."
            )
        await grpc_server.start()

        try:
            yield
        finally:
            await grpc_server.stop(5.0)
            await effective_worker.drain()
            if client is not None:
                await client.aclose()
            if redis_client is not None:
                await redis_client.aclose()
            if pool is not None:
                await pool.close()
            if own_tracer:
                telemetry.tracer_provider.shutdown()
            if own_meter:
                telemetry.meter_provider.shutdown()

    app = FastAPI(lifespan=_lifespan)

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=telemetry.tracer_provider,
        meter_provider=telemetry.meter_provider,
        excluded_urls="/healthz",
        exclude_spans=_EXCLUDED_ASGI_SPANS,
    )

    @app.get("/healthz")
    async def _healthz() -> JSONResponse:
        probe = probe_slot[0]
        if probe is None:
            return JSONResponse(
                content={"status": "degraded", "db": "down", "mq": "down"},
                status_code=503,
            )
        db_ok, mq_ok = await asyncio.gather(
            _probe_sicher(probe.check_database()),
            _probe_sicher(probe.check_mq()),
        )
        gesund = db_ok and mq_ok
        return JSONResponse(
            content={
                "status": "ok" if gesund else "degraded",
                "db": "ok" if db_ok else "down",
                "mq": "ok" if mq_ok else "down",
            },
            status_code=200 if gesund else 503,
        )

    return app
