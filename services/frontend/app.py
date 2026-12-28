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
from typing import Final, Protocol, cast

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from services.frontend.auth.sessions import PostgresSessionStore, SessionStoreProtocol
from services.frontend.auth.tokens import TokenIssuer, TokenIssuerProtocol
from services.frontend.auth.users import (
    AdminUserRepositoryProtocol,
    DatabasePool,
    PostgresUserRepository,
    UserRepositoryProtocol,
)
from services.frontend.auth_api import AuthServices, build_auth_router
from services.frontend.config import FrontendSettings

_TASK_MARKER: Final[str] = "TASK-60: noch nicht implementiert"


class FrontendHealthProbe(Protocol):
    """Vertrag für die Zustandsprüfung der abhängigen Dienste."""

    async def is_healthy(self) -> bool:
        """Prüft, ob die abhängigen Dienste erreichbar sind.

        Returns:
            ``True``, wenn alle geprüften Dienste erreichbar sind, sonst
            ``False``.
        """
        ...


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


def create_frontend_app(
    settings: FrontendSettings | None = None,
    *,
    user_repository: UserRepositoryProtocol | None = None,
    admin_repository: AdminUserRepositoryProtocol | None = None,
    session_store: SessionStoreProtocol | None = None,
    token_issuer: TokenIssuerProtocol | None = None,
    health_probe: FrontendHealthProbe | None = None,
    logger: logging.Logger | None = None,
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

    Returns:
        Die konfigurierte ``FastAPI``-Anwendung.
    """
    resolved_settings = settings or FrontendSettings.from_env()
    resolved_issuer: TokenIssuerProtocol = token_issuer or TokenIssuer(
        issuer=resolved_settings.auth_issuer,
        ttl_seconds=resolved_settings.token_ttl_seconds,
    )

    # Stand-in-Pool: Die DB-abhängigen Repos/Stores werden erst mit der
    # TASK-60-Implementierung an einen echten Pool gebunden; die Handler sind
    # Gerüste und greifen noch nicht auf sie zu.
    placeholder_pool = cast("DatabasePool", None)
    repository_placeholder = PostgresUserRepository(placeholder_pool)
    resolved_users: UserRepositoryProtocol = user_repository or repository_placeholder
    resolved_admin: AdminUserRepositoryProtocol = admin_repository or repository_placeholder
    resolved_sessions: SessionStoreProtocol = session_store or PostgresSessionStore(
        placeholder_pool
    )

    services = AuthServices(
        settings=resolved_settings,
        users=resolved_users,
        admin_users=resolved_admin,
        sessions=resolved_sessions,
        issuer=resolved_issuer,
    )

    probe_slot: list[FrontendHealthProbe | None] = [health_probe]

    @asynccontextmanager
    async def _lifespan(_: FastAPI) -> AsyncGenerator[None]:
        # Der Aufbau der fehlenden DB-Abhängigkeiten (Pool, Migrationen,
        # Seed, Repos/Store sowie Default-Probe mit SELECT 1) folgt mit
        # TASK-60.
        if (
            user_repository is None
            or admin_repository is None
            or session_store is None
            or health_probe is None
        ):
            raise NotImplementedError(_TASK_MARKER)
        yield

    app = FastAPI(lifespan=_lifespan)
    app.include_router(build_auth_router(services))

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
