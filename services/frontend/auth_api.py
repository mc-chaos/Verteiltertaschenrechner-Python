#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth_api.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi

"""Auth-Routen des Frontend-BFF.

Das Modul bündelt die Browser-Endpunkte (``/api/*``) und die internen
Token-Endpunkte (``/auth/*`` samt OIDC-Discovery) sowie die Fehlertexte des
Auth-Vertrags. Die Handler sind Gerüste und werfen ``NotImplementedError``, bis
TASK-60 die Logik umsetzt.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from fastapi import APIRouter

from services.frontend.auth.sessions import SessionStoreProtocol
from services.frontend.auth.tokens import TokenIssuerProtocol
from services.frontend.auth.users import AdminUserRepositoryProtocol, UserRepositoryProtocol
from services.frontend.config import FrontendSettings
from services.frontend.schemas import (
    AdminUserCreateRequest,
    AdminUserListResponse,
    AdminUserResponse,
    AdminUserUpdateRequest,
    LoginRequest,
)

SESSION_COOKIE_NAME: Final[str] = "calc_session"
CSRF_COOKIE_NAME: Final[str] = "calc_csrf"
LOGIN_FAILED_DETAIL: Final[str] = "Anmeldung fehlgeschlagen."
NOT_AUTHENTICATED_DETAIL: Final[str] = "Nicht angemeldet."
CSRF_INVALID_DETAIL: Final[str] = "Das CSRF-Token ist ungültig."
ADMIN_REQUIRED_DETAIL: Final[str] = "Admin-Rechte erforderlich."
USER_NOT_FOUND_DETAIL: Final[str] = "Der Nutzer wurde nicht gefunden."
USERNAME_TAKEN_DETAIL: Final[str] = "Der Nutzername ist bereits vergeben."
SELF_LOCK_DETAIL: Final[str] = "Das eigene Konto kann nicht gesperrt werden."
SELF_DELETE_DETAIL: Final[str] = "Das eigene Konto kann nicht gelöscht werden."
WORKLOAD_GRANT: Final[str] = "client_credentials"
WORKLOAD_SCOPE: Final[str] = "otlp.export"
TOKEN_EXCHANGE_GRANT: Final[str] = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN_TYPE_URI: Final[str] = "urn:ietf:params:oauth:token-type:access_token"
CALCOPS_SCOPE: Final[str] = "invoke"
MAX_AUTH_BODY_BYTES: Final[int] = 65536
NO_STORE_HEADERS: Final[dict[str, str]] = {"Cache-Control": "no-store", "Pragma": "no-cache"}

_TASK_MARKER: Final[str] = "TASK-60: noch nicht implementiert"


@dataclass(frozen=True)
class AuthServices:
    """Bündel aller Abhängigkeiten der Auth-Routen.

    Attributes:
        settings: Die Prozesskonfiguration.
        users: Lesendes Nutzer-Repository.
        admin_users: Admin-Verwaltungs-Repository.
        sessions: Session-Store.
        issuer: Lokaler Token-Aussteller.
        clock: Zeitquelle für Ablauf- und Rate-Limit-Prüfungen.

    Beispiel:
        >>> AuthServices(settings, users, admin_users, sessions, issuer)
        AuthServices(...)
    """

    settings: FrontendSettings
    users: UserRepositoryProtocol
    admin_users: AdminUserRepositoryProtocol
    sessions: SessionStoreProtocol
    issuer: TokenIssuerProtocol
    clock: Callable[[], float] = time.time


def build_auth_router(services: AuthServices) -> APIRouter:
    """Baut den APIRouter mit allen Auth-Routen des Frontend-BFF.

    Die Handler sind Gerüste und werfen ``NotImplementedError``; die Routen
    samt Pfaden und Statuscodes entsprechen bereits dem Auth-Vertrag.

    Args:
        services: Das Abhängigkeits-Bündel der Auth-Routen.

    Returns:
        Den konfigurierten ``APIRouter``.
    """
    router = APIRouter()

    @router.post("/api/login", status_code=200)
    async def login(body: LoginRequest) -> dict[str, object]:
        raise NotImplementedError(_TASK_MARKER)

    @router.post("/api/logout", status_code=204)
    async def logout() -> None:
        raise NotImplementedError(_TASK_MARKER)

    @router.get("/api/session")
    async def session() -> dict[str, object]:
        raise NotImplementedError(_TASK_MARKER)

    @router.get("/api/admin/users")
    async def admin_list_users() -> AdminUserListResponse:
        raise NotImplementedError(_TASK_MARKER)

    @router.post("/api/admin/users", status_code=201)
    async def admin_create_user(body: AdminUserCreateRequest) -> AdminUserResponse:
        raise NotImplementedError(_TASK_MARKER)

    @router.patch("/api/admin/users/{user_id}")
    async def admin_update_user(user_id: int, body: AdminUserUpdateRequest) -> AdminUserResponse:
        raise NotImplementedError(_TASK_MARKER)

    @router.delete("/api/admin/users/{user_id}", status_code=204)
    async def admin_delete_user(user_id: int) -> None:
        raise NotImplementedError(_TASK_MARKER)

    @router.get("/auth/jwks")
    async def jwks() -> dict[str, object]:
        raise NotImplementedError(_TASK_MARKER)

    @router.post("/auth/workload-token")
    async def workload_token() -> dict[str, object]:
        raise NotImplementedError(_TASK_MARKER)

    @router.post("/auth/token-exchange")
    async def token_exchange() -> dict[str, object]:
        raise NotImplementedError(_TASK_MARKER)

    @router.get("/.well-known/openid-configuration")
    async def openid_configuration() -> dict[str, object]:
        raise NotImplementedError(_TASK_MARKER)

    return router
