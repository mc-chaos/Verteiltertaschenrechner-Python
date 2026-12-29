#!/usr/bin/env python3
# Linting: ruff check services/frontend/app.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi

"""FastAPI-Anwendung des Frontend-BFF.

Das Modul baut die Frontend-Anwendung: die Auth-Routen, ``GET /healthz`` und
``GET /api/health``. Der Lifespan baut die fehlenden Abhängigkeiten
(Datenbank-Pool, Migrationen, Seed, Repositories, Session-Store und
Token-Aussteller) auf.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Awaitable
from contextlib import asynccontextmanager
from typing import Protocol, cast
from urllib.parse import quote

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from redis.asyncio import Redis, from_url

from services.frontend.auth.seed import ensure_schema_and_seed
from services.frontend.auth.sessions import PostgresSessionStore, SessionStoreProtocol
from services.frontend.auth.tokens import TokenIssuer, TokenIssuerProtocol
from services.frontend.auth.users import (
    AdminUserRepositoryProtocol,
    DatabaseConnection,
    DatabasePool,
    PostgresUserRepository,
    UserRepositoryProtocol,
)
from services.frontend.auth_api import AuthServices, build_auth_router
from services.frontend.calculation_api import (
    CalculationServices,
    build_calculation_router,
    build_otel_router,
)
from services.frontend.config import FrontendSettings, seed_accounts
from services.frontend.grpc_client import BackendGrpcClient, BackendGrpcClientProtocol
from services.frontend.mq_reader import (
    RedisStreamClient,
    ResultStreamReader,
    ResultStreamReaderProtocol,
)
from services.frontend.otel_gateway import OtelGateway, OtelGatewayProtocol
from services.frontend.recent_records import (
    PostgresRecentCalculationsReader,
    RecentCalculationsReaderProtocol,
)
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.migrations import MigrationConnection


class FrontendHealthProbe(Protocol):
    """Vertrag für die Zustandsprüfung der abhängigen Dienste."""

    async def is_healthy(self) -> bool:
        """Prüft, ob die abhängigen Dienste erreichbar sind.

        Returns:
            ``True``, wenn alle geprüften Dienste erreichbar sind, sonst
            ``False``.
        """
        ...


class _DefaultHealthProbe:
    """Standard-Zustandsprüfung über den Datenbank-Pool (``SELECT 1``)."""

    def __init__(self, pool: DatabasePool) -> None:
        """Initialisiert die Probe mit dem Connection-Pool.

        Args:
            pool: Der ``asyncpg``-Connection-Pool.
        """
        self._pool = pool

    async def is_healthy(self) -> bool:
        """Prüft die Datenbank mit einem ``SELECT 1``.

        Returns:
            ``True`` bei Erfolg, ``False`` bei jeder Ausnahme.
        """
        try:
            async with self._pool.acquire() as connection:
                await cast("DatabaseConnection", connection).fetchval("SELECT 1")
            return True
        except Exception:
            return False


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


async def _erstelle_pool(settings: FrontendSettings) -> asyncpg.Pool:
    """Baut den ``asyncpg``-Pool aus den Frontend-Einstellungen."""
    return await asyncpg.create_pool(  # pyright: ignore[reportUnknownMemberType]
        dsn=settings.database_dsn(),
        min_size=settings.db_min_pool_size,
        max_size=settings.db_max_pool_size,
        reset=reset_stateless_pg_connection,
    )


def _redis_dsn(settings: FrontendSettings) -> str:
    """Baut die Redis-DSN aus ``redis_url`` oder Host/Port/Passwort.

    Args:
        settings: Die Prozesskonfiguration.

    Returns:
        Die vollständige ``redis://``-DSN.
    """
    if settings.redis_url is not None:
        return settings.redis_url
    host = settings.redis_host + ":" + str(settings.redis_port)
    userinfo = quote(settings.redis_password, safe="")
    if userinfo:
        return "redis://:" + userinfo + "@" + host + "/0"
    return "redis://" + host + "/0"


def create_frontend_app(
    settings: FrontendSettings | None = None,
    *,
    user_repository: UserRepositoryProtocol | None = None,
    admin_repository: AdminUserRepositoryProtocol | None = None,
    session_store: SessionStoreProtocol | None = None,
    token_issuer: TokenIssuerProtocol | None = None,
    health_probe: FrontendHealthProbe | None = None,
    logger: logging.Logger | None = None,
    grpc_client: BackendGrpcClientProtocol | None = None,
    result_reader: ResultStreamReaderProtocol | None = None,
    recent_reader: RecentCalculationsReaderProtocol | None = None,
    otel_gateway: OtelGatewayProtocol | None = None,
) -> FastAPI:
    """Baut die FastAPI-App des Frontend-BFF.

    Fehlende Abhängigkeiten werden aus ``settings`` aufgebaut; injizierte
    Ressourcen werden beim Shutdown nicht geschlossen. ``GET /healthz`` liefert
    immer ``200``; ``GET /api/health`` prüft den Zustand über die
    ``FrontendHealthProbe`` (``200`` bei ``ok``, sonst ``503``).

    Args:
        settings: Die Prozesskonfiguration; ohne Angabe aus der Umgebung.
        user_repository: Optional injiziertes Lese-Repository.
        admin_repository: Optional injiziertes Admin-Repository.
        session_store: Optional injizierter Session-Store.
        token_issuer: Optional injizierter Token-Aussteller.
        health_probe: Optional injizierte Zustandsprüfung.
        logger: Optional injizierter Logger.
        grpc_client: Optional injizierter gRPC-Client zum Backend (TASK-61).
        result_reader: Optional injizierter Redis-Stream-Leser (TASK-61).
        recent_reader: Optional injizierter Historien-Leser (TASK-61).
        otel_gateway: Optional injiziertes OTel-Gateway (TASK-61).

    Returns:
        Die konfigurierte ``FastAPI``-Anwendung.
    """
    resolved_settings = settings or FrontendSettings.from_env()
    resolved_logger = logger or logging.getLogger(__name__)

    resolved_issuer: TokenIssuerProtocol = token_issuer or TokenIssuer(
        issuer=resolved_settings.auth_issuer,
        ttl_seconds=resolved_settings.token_ttl_seconds,
    )

    placeholder_pool = cast("DatabasePool", None)
    placeholder_repo = PostgresUserRepository(placeholder_pool)

    services = AuthServices(
        settings=resolved_settings,
        users=user_repository or placeholder_repo,
        admin_users=admin_repository or placeholder_repo,
        sessions=session_store or PostgresSessionStore(placeholder_pool),
        issuer=resolved_issuer,
    )

    calculation_services = CalculationServices(
        settings=resolved_settings,
        sessions=services.sessions,
        issuer=resolved_issuer,
        grpc_client=grpc_client,
        result_reader=result_reader,
        recent_reader=recent_reader,
        otel_gateway=otel_gateway,
    )

    probe_slot: list[FrontendHealthProbe | None] = [health_probe]

    @asynccontextmanager
    async def _lifespan(_: FastAPI) -> AsyncGenerator[None]:
        pool: asyncpg.Pool | None = None
        redis_client: Redis | None = None
        needs_db = (
            user_repository is None
            or admin_repository is None
            or session_store is None
            or health_probe is None
            or recent_reader is None
        )
        if needs_db:
            pool = await _erstelle_pool(resolved_settings)
            repo = PostgresUserRepository(cast("DatabasePool", pool))
            async with pool.acquire() as connection:  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                await ensure_schema_and_seed(
                    cast("MigrationConnection", connection),
                    repo,
                    seed_accounts(resolved_settings),
                    logger=resolved_logger,
                )
            if user_repository is None:
                services.users = repo
            if admin_repository is None:
                services.admin_users = repo
            if session_store is None:
                services.sessions = PostgresSessionStore(cast("DatabasePool", pool))
                calculation_services.sessions = services.sessions
            if health_probe is None:
                probe_slot[0] = _DefaultHealthProbe(cast("DatabasePool", pool))
            if recent_reader is None:
                calculation_services.recent_reader = PostgresRecentCalculationsReader(
                    cast("DatabasePool", pool)
                )
        if grpc_client is None:
            calculation_services.grpc_client = BackendGrpcClient(
                resolved_settings.backend_grpc_target, resolved_settings.grpc_timeout_seconds
            )
        if otel_gateway is None:
            calculation_services.otel_gateway = OtelGateway(
                resolved_issuer,
                traces_url=resolved_settings.otel_traces_url,
                metrics_url=resolved_settings.otel_metrics_url,
                logs_url=resolved_settings.otel_logs_url,
                ca_cert_file=resolved_settings.otlp_ca_cert_file,
                request_timeout_seconds=resolved_settings.otel_request_timeout_seconds,
            )
        if result_reader is None:
            redis_client = from_url(
                _redis_dsn(resolved_settings),
                max_connections=resolved_settings.redis_max_connections,
            )
            calculation_services.result_reader = ResultStreamReader(
                cast("RedisStreamClient", redis_client)
            )
        try:
            yield
        finally:
            if redis_client is not None:
                await redis_client.aclose()
            if pool is not None:
                await pool.close()

    app = FastAPI(lifespan=_lifespan)
    app.include_router(build_auth_router(services))
    app.include_router(build_calculation_router(calculation_services))
    app.include_router(build_otel_router(calculation_services))

    @app.get("/healthz")
    async def _healthz() -> JSONResponse:
        return JSONResponse(content={"status": "ok"})

    @app.get("/api/health")
    async def _api_health() -> JSONResponse:
        probe = probe_slot[0]
        if probe is None:
            return JSONResponse(
                content={"status": "degraded", "db": "down"},
                status_code=503,
            )
        db_ok = await _probe_sicher(probe.is_healthy())
        return JSONResponse(
            content={
                "status": "ok" if db_ok else "degraded",
                "db": "ok" if db_ok else "down",
            },
            status_code=200 if db_ok else 503,
        )

    return app
