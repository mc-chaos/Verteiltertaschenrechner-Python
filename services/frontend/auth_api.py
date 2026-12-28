#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth_api.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi

"""Auth-Routen des Frontend-BFF.

Das Modul bündelt die Browser-Endpunkte (``/api/*``) und die internen
Token-Endpunkte (``/auth/*`` samt OIDC-Discovery) sowie die Fehlertexte des
Auth-Vertrags.
"""

from __future__ import annotations

import hmac
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final
from urllib.parse import parse_qsl

import jwt
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from services.frontend.auth.passwords import (
    dummy_password_hash,
    hash_password,
    verify_password,
)
from services.frontend.auth.sessions import SessionIdentity, SessionStoreProtocol
from services.frontend.auth.tokens import (
    AUDIENCE_CALCOPS,
    AUDIENCE_OTLP,
    ROLE_SERVICE,
    TokenIssuerProtocol,
)
from services.frontend.auth.users import (
    AdminUserRepositoryProtocol,
    UserRecord,
    UserRepositoryProtocol,
    normalize_username,
)
from services.frontend.config import FrontendSettings
from services.frontend.rate_limit import LoginRateLimiter, MintRateLimiter
from services.frontend.schemas import AdminUserCreateRequest, AdminUserUpdateRequest, LoginRequest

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

_WORKLOAD_CLIENT_ERROR: Final[str] = "Client-Anmeldung fehlgeschlagen."
_WORKLOAD_NOT_CONFIGURED: Final[str] = "Der Token-Dienst ist nicht konfiguriert."
_LOGIN_RATE_LIMIT_DETAIL: Final[str] = "Zu viele Anmeldeversuche."
_BODY_LIMIT_DETAIL: Final[str] = "Der Anfragekörper ist zu groß."


@dataclass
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


def _tls_active(request: Request) -> bool:
    """Ermittelt, ob die Anfrage über TLS eintrifft.

    Args:
        request: Die eingehende Anfrage.

    Returns:
        ``True`` bei ``https``-Schema oder ``X-Forwarded-Proto: https``.
    """
    if request.url.scheme == "https":
        return True
    return request.headers.get("x-forwarded-proto", "").lower() == "https"


async def _read_form_body(request: Request) -> dict[str, str]:
    """Liest den Form-Body und begrenzt seine Größe.

    Args:
        request: Die eingehende Anfrage.

    Returns:
        Die geparsten Formularfelder.

    Raises:
        HTTPException: Mit ``413`` bei überschrittenem Body-Limit.
    """
    content_length = request.headers.get("content-length")
    if (
        content_length is not None
        and content_length.isdigit()
        and int(content_length) > MAX_AUTH_BODY_BYTES
    ):
        raise HTTPException(
            status_code=413, detail=_BODY_LIMIT_DETAIL, headers=dict(NO_STORE_HEADERS)
        )
    body = await request.body()
    if len(body) > MAX_AUTH_BODY_BYTES:
        raise HTTPException(
            status_code=413, detail=_BODY_LIMIT_DETAIL, headers=dict(NO_STORE_HEADERS)
        )
    return dict(parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True))


def _oauth_error(
    status_code: int,
    error: str,
    description: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Baut eine OAuth-Fehlerhülle mit ``no-store``-Headern.

    Args:
        status_code: Der HTTP-Status.
        error: Der OAuth-Fehlercode.
        description: Optionale deutsche Beschreibung.
        extra_headers: Zusätzliche Header (z. B. ``WWW-Authenticate``).

    Returns:
        Die JSON-Antwort.
    """
    body: dict[str, object] = {"error": error}
    if description is not None:
        body["error_description"] = description
    headers = dict(NO_STORE_HEADERS)
    if extra_headers is not None:
        headers.update(extra_headers)
    return JSONResponse(content=body, status_code=status_code, headers=headers)


def _public_user(record: UserRecord) -> dict[str, object]:
    """Bildet einen ``UserRecord`` auf die öffentliche Darstellung ab.

    Args:
        record: Der Nutzer-Datensatz.

    Returns:
        Ein Dictionary ohne Passwort-Hash.
    """
    return {
        "id": record.user_id,
        "username": record.username,
        "role": record.role,
        "disabled": record.disabled,
    }


def _client_credentials_valid(services: AuthServices, client_id: str, geheim: str) -> bool:
    """Prüft Client-ID und -Secret in konstanter Zeit.

    Args:
        services: Das Abhängigkeits-Bündel mit der OTLP-Konfiguration.
        client_id: Die übermittelte Client-ID.
        geheim: Das übermittelte Client-Secret.

    Returns:
        ``True``, wenn die Anmeldedaten zum aktuellen oder vorherigen Secret
        passen.
    """
    erwartete_id = services.settings.otlp_client_id or ""
    if not hmac.compare_digest(client_id.encode("utf-8"), erwartete_id.encode("utf-8")):
        return False
    erwartetes_geheimnis = services.settings.otlp_client_secret or ""
    if hmac.compare_digest(geheim.encode("utf-8"), erwartetes_geheimnis.encode("utf-8")):
        return True
    previous = services.settings.otlp_client_secret_previous
    if previous:
        return hmac.compare_digest(geheim.encode("utf-8"), previous.encode("utf-8"))
    return False


def build_auth_router(services: AuthServices) -> APIRouter:
    """Baut den APIRouter mit allen Auth-Routen des Frontend-BFF.

    Args:
        services: Das Abhängigkeits-Bündel der Auth-Routen.

    Returns:
        Den konfigurierten ``APIRouter``.
    """
    router = APIRouter()
    login_limiter = LoginRateLimiter()
    mint_limiter = MintRateLimiter()

    async def _require_session(request: Request) -> tuple[str, SessionIdentity]:
        raw_id = request.cookies.get(SESSION_COOKIE_NAME)
        if not raw_id:
            raise HTTPException(
                status_code=401,
                detail=NOT_AUTHENTICATED_DETAIL,
                headers={"WWW-Authenticate": "Session"},
            )
        identity = await services.sessions.get(raw_id)
        if identity is None:
            raise HTTPException(
                status_code=401,
                detail=NOT_AUTHENTICATED_DETAIL,
                headers={"WWW-Authenticate": "Session"},
            )
        return raw_id, identity

    def _require_admin(identity: SessionIdentity) -> None:
        if identity.role != "admin":
            raise HTTPException(status_code=403, detail=ADMIN_REQUIRED_DETAIL)

    async def _require_csrf(request: Request, identity: SessionIdentity) -> None:
        header = request.headers.get("X-CSRF-Token")
        if not await services.sessions.validate_csrf(header, identity):
            raise HTTPException(status_code=403, detail=CSRF_INVALID_DETAIL)

    @router.post("/api/login", status_code=200)
    async def login(body: LoginRequest, request: Request) -> JSONResponse:
        normalized = normalize_username(body.username)
        retry = login_limiter.allow(normalized)
        if retry is not None:
            raise HTTPException(
                status_code=429,
                detail=_LOGIN_RATE_LIMIT_DETAIL,
                headers={"Retry-After": str(retry)},
            )
        record = await services.users.get_by_username(normalized)
        if record is None or record.disabled:
            verify_password(body.password, dummy_password_hash())
            raise HTTPException(
                status_code=401,
                detail=LOGIN_FAILED_DETAIL,
                headers={"WWW-Authenticate": "Session"},
            )
        if not verify_password(body.password, record.password_hash):
            raise HTTPException(
                status_code=401,
                detail=LOGIN_FAILED_DETAIL,
                headers={"WWW-Authenticate": "Session"},
            )
        raw_id, csrf = await services.sessions.create(record.user_id, record.role)
        login_limiter.reset(normalized)
        response = JSONResponse(content={"user": {"name": record.username, "role": record.role}})
        secure = _tls_active(request)
        response.set_cookie(
            SESSION_COOKIE_NAME, raw_id, httponly=True, samesite="lax", path="/", secure=secure
        )
        response.set_cookie(
            CSRF_COOKIE_NAME, csrf, httponly=False, samesite="lax", path="/", secure=secure
        )
        return response

    @router.post("/api/logout", status_code=204)
    async def logout(request: Request) -> Response:
        raw_id, identity = await _require_session(request)
        await _require_csrf(request, identity)
        await services.sessions.delete(raw_id)
        response = Response(status_code=204)
        response.delete_cookie(SESSION_COOKIE_NAME, path="/")
        response.delete_cookie(CSRF_COOKIE_NAME, path="/")
        return response

    @router.get("/api/session")
    async def session(request: Request) -> JSONResponse:
        _, identity = await _require_session(request)
        return JSONResponse(content={"user": {"name": identity.username, "role": identity.role}})

    @router.get("/api/admin/users")
    async def admin_list_users(request: Request) -> dict[str, object]:
        _, identity = await _require_session(request)
        _require_admin(identity)
        records = await services.admin_users.list_all()
        return {"items": [_public_user(record) for record in records]}

    @router.post("/api/admin/users", status_code=201)
    async def admin_create_user(
        body: AdminUserCreateRequest, request: Request
    ) -> dict[str, object]:
        _, identity = await _require_session(request)
        _require_admin(identity)
        await _require_csrf(request, identity)
        normalized = normalize_username(body.username)
        hashed = hash_password(body.password)
        record = await services.admin_users.create(normalized, hashed, body.role)
        if record is None:
            raise HTTPException(status_code=409, detail=USERNAME_TAKEN_DETAIL)
        return _public_user(record)

    @router.patch("/api/admin/users/{user_id}")
    async def admin_update_user(
        user_id: int, body: AdminUserUpdateRequest, request: Request
    ) -> dict[str, object]:
        _, identity = await _require_session(request)
        _require_admin(identity)
        await _require_csrf(request, identity)
        if user_id == identity.user_id and (
            (body.role is not None and body.role != "admin") or body.disabled is True
        ):
            raise HTTPException(status_code=400, detail=SELF_LOCK_DETAIL)
        hashed = hash_password(body.password) if body.password is not None else None
        record = await services.admin_users.update(
            user_id,
            role=body.role,
            disabled=body.disabled,
            password_hash=hashed,
        )
        if record is None:
            raise HTTPException(status_code=404, detail=USER_NOT_FOUND_DETAIL)
        await services.sessions.delete_for_user(user_id)
        return _public_user(record)

    @router.delete("/api/admin/users/{user_id}", status_code=204)
    async def admin_delete_user(user_id: int, request: Request) -> Response:
        _, identity = await _require_session(request)
        _require_admin(identity)
        await _require_csrf(request, identity)
        if user_id == identity.user_id:
            raise HTTPException(status_code=400, detail=SELF_DELETE_DETAIL)
        if not await services.admin_users.delete(user_id):
            raise HTTPException(status_code=404, detail=USER_NOT_FOUND_DETAIL)
        await services.sessions.delete_for_user(user_id)
        return Response(status_code=204)

    @router.get("/auth/jwks")
    async def jwks() -> dict[str, object]:
        return services.issuer.jwks()

    @router.post("/auth/workload-token")
    async def workload_token(request: Request) -> JSONResponse:
        form = await _read_form_body(request)
        grant = form.get("grant_type")
        client_id = form.get("client_id", "")
        geheim = form.get("client_secret", "")
        if grant != WORKLOAD_GRANT:
            return _oauth_error(400, "invalid_request")
        if services.settings.otlp_client_id is None or services.settings.otlp_client_secret is None:
            return _oauth_error(503, "temporarily_unavailable", _WORKLOAD_NOT_CONFIGURED)
        if not _client_credentials_valid(services, client_id, geheim):
            return _oauth_error(
                401,
                "invalid_client",
                _WORKLOAD_CLIENT_ERROR,
                extra_headers={"WWW-Authenticate": "Bearer"},
            )
        raw_jwt = services.issuer.issue(
            subject=client_id,
            name=client_id,
            role=ROLE_SERVICE,
            audience=AUDIENCE_OTLP,
            scope=WORKLOAD_SCOPE,
        )
        return JSONResponse(
            content={
                "access_token": raw_jwt,
                "token_type": "Bearer",
                "expires_in": services.issuer.ttl_seconds,
            },
            headers=dict(NO_STORE_HEADERS),
        )

    @router.post("/auth/token-exchange")
    async def token_exchange(request: Request) -> JSONResponse:
        form = await _read_form_body(request)
        if form.get("grant_type") != TOKEN_EXCHANGE_GRANT:
            return _oauth_error(400, "unsupported_grant_type")
        jwt_value = form.get("subject_token")
        if not jwt_value:
            return _oauth_error(400, "invalid_request")
        if form.get("subject_token_type") != ACCESS_TOKEN_TYPE_URI:
            return _oauth_error(400, "invalid_request")
        if form.get("audience") != AUDIENCE_CALCOPS:
            return _oauth_error(400, "invalid_target")
        if form.get("scope") != CALCOPS_SCOPE:
            return _oauth_error(400, "invalid_scope")
        try:
            claims = services.issuer.verify_access_token(jwt_value, audience="backend")
        except jwt.InvalidTokenError:
            return _oauth_error(401, "invalid_token")
        sub = str(claims["sub"])
        retry = mint_limiter.allow(sub)
        if retry is not None:
            return _oauth_error(
                429,
                "temporarily_unavailable",
                extra_headers={"Retry-After": str(retry)},
            )
        raw_jwt = services.issuer.issue(
            subject=sub,
            name=str(claims.get("name") or sub),
            role=str(claims.get("role") or "user"),
            audience=AUDIENCE_CALCOPS,
            scope=CALCOPS_SCOPE,
        )
        return JSONResponse(
            content={
                "access_token": raw_jwt,
                "issued_token_type": ACCESS_TOKEN_TYPE_URI,
                "token_type": "Bearer",
                "expires_in": services.issuer.ttl_seconds,
                "scope": CALCOPS_SCOPE,
            },
            headers=dict(NO_STORE_HEADERS),
        )

    @router.get("/.well-known/openid-configuration")
    async def openid_configuration() -> dict[str, object]:
        issuer = services.issuer.issuer
        return {
            "issuer": issuer,
            "jwks_uri": f"{issuer}/auth/jwks",
            "token_endpoint": f"{issuer}/auth/workload-token",
            "grant_types_supported": [WORKLOAD_GRANT, TOKEN_EXCHANGE_GRANT],
            "id_token_signing_alg_values_supported": ["RS256"],
        }

    return router
