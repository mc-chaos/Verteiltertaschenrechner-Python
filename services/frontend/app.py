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
import logging
import math
import secrets
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from typing import Annotated, Any, Literal, Protocol, Self, cast
from urllib.parse import parse_qs
from uuid import UUID, uuid4

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import httpx
import jwt
import redis.asyncio as redis_asyncio
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.asyncpg import (  # pyright: ignore[reportMissingTypeStubs]
    AsyncPGInstrumentor,
)
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel, ConfigDict, Field, model_validator

from services.frontend.auth import passwords as password_tools
from services.frontend.auth.passwords import verify_password
from services.frontend.auth.seed import ensure_schema_and_seed, seed_users
from services.frontend.auth.sessions import (
    SessionIdentity,
    SessionPolicy,
    SessionPool,
    SessionStore,
    SessionStoreProtocol,
)
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import (
    AdminUserRepositoryProtocol,
    UserCreatorProtocol,
    UserPool,
    UserRecord,
    UserRepository,
    UserRepositoryProtocol,
)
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
    build_otel_http_client,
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
from services.shared.migrations import MigrationConnection
from services.shared.models import (
    CalculateApiRequest,
    CalculationRecord,
    SubmitCalculationCommand,
)
from services.shared.otel import (
    AsyncTcpRelay,
    OtelStdlibLoggingHandler,
    configure_otel,
    configure_otel_logs,
    configure_otel_metrics,
)
from services.shared.soap_protocol import (
    SoapClientFaultError,
    SoapEnvelopeError,
    SoapServerFaultError,
)

_ALLOWED_OTLP_CONTENT_TYPES = {"application/json", "application/x-protobuf"}
_MAX_TRACKED_KEYS = 4096
_MAX_BACKOFF_SECONDS = 900
_EXCLUDE_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]
_FRONTEND_LOGGER_NAME = "calculator.frontend"
_METER_NAME = "calculator.frontend"
_OtlpSignal = Literal["traces", "metrics", "logs"]

_SESSION_COOKIE = "calc_session"
_CSRF_COOKIE = "calc_csrf"
_LOGIN_FAILED = "Anmeldung fehlgeschlagen."
_AUTH_CHALLENGE = {"WWW-Authenticate": "Session"}
# Konstanter Dummy-Hash: unbekannte Nutzer durchlaufen dieselbe teure
# Argon2-Verifikation wie bekannte, damit die Laufzeit nichts verrät.
_DUMMY_PASSWORD_HASH = password_tools.hash_password("dummy-password-for-timing")
_WORKLOAD_TOKEN_GRANT_TYPE = "client_credentials"
_WORKLOAD_TOKEN_AUDIENCE = "otlp-collector"
_WORKLOAD_TOKEN_SCOPE = "otlp.export"
_WORKLOAD_TOKEN_FAILED = "Client-Anmeldung fehlgeschlagen."
_WORKLOAD_TOKEN_CHALLENGE = {"WWW-Authenticate": "Bearer"}
_WORKLOAD_TOKEN_FALLBACK_TTL_SECONDS = 60
_SESSION_POLICY = SessionPolicy(
    absolute_lifetime=timedelta(hours=12),
    inactivity_timeout=timedelta(minutes=30),
    touch_interval=timedelta(minutes=1),
)
_TOKEN_EXCHANGE_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange"
_ACCESS_TOKEN_TYPE_URN = "urn:ietf:params:oauth:token-type:access_token"
_TOKEN_EXCHANGE_AUDIENCE = "calcops"
_TOKEN_EXCHANGE_SCOPE = "invoke"
_MAX_AUTH_BODY_BYTES = 64 * 1024
# RFC 6749 §5.1: Token-Antworten dürfen weder gespeichert noch zwischengespeichert werden.
_NO_STORE_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache"}


class LoginRequest(BaseModel):
    """Login-Payload der Browser-API; unbekannte Felder werden abgewiesen."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class AdminUserCreateRequest(BaseModel):
    """Anlage-Payload der Admin-Nutzerverwaltung."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    role: Literal["admin", "user"]


class AdminUserUpdateRequest(BaseModel):
    """Änderungs-Payload; mindestens ein Feld muss gesetzt sein."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "user"] | None = None
    disabled: bool | None = None
    password: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _require_change(self) -> Self:
        """Weist ein leeres Änderungsobjekt zurück.

        Raises:
            ValueError: Wenn kein Feld gesetzt ist; FastAPI antwortet mit 422.
        """
        if self.role is None and self.disabled is None and self.password is None:
            raise ValueError("Mindestens ein Feld muss gesetzt sein.")
        return self


class AdminUserResponse(BaseModel):
    """Öffentliche Sicht auf einen Nutzer ohne Passwort-Hash."""

    id: int
    username: str
    role: str
    disabled: bool


class AdminUserListResponse(BaseModel):
    """Liste öffentlicher Nutzer-Datensätze."""

    items: list[AdminUserResponse]


def _public_user(record: UserRecord) -> AdminUserResponse:
    """Bildet einen Datensatz auf die öffentliche Antwort ab.

    Args:
        record: Nutzer-Datensatz aus dem Repository.

    Returns:
        Antwort ohne Passwort-Hash.
    """
    return AdminUserResponse(
        id=record.user_id,
        username=record.username,
        role=record.role,
        disabled=record.disabled,
    )


def _unauthorized() -> HTTPException:
    """Erzeugt die einheitliche ``401``-Antwort für fehlende Sessions."""
    return HTTPException(
        status_code=401,
        detail="Nicht angemeldet.",
        headers=dict(_AUTH_CHALLENGE),
    )


def _oauth_error(
    status_code: int,
    error: str,
    headers: Mapping[str, str] | None = None,
    description: str | None = None,
) -> JSONResponse:
    """Erzeugt einen einheitlichen OAuth-Fehlerbody ohne interne Details.

    Args:
        status_code: HTTP-Status der Fehlerantwort.
        error: OAuth-Fehlercode ohne interne Details.
        headers: Optionale zusätzliche Antwort-Header, etwa ``Retry-After``.
        description: Optionale deutsche Fehlerbeschreibung nach RFC 6749 §5.2.
    """
    merged_headers = {
        "Cache-Control": "no-store",
        "Pragma": "no-cache",
        **(headers or {}),
    }
    content = {"error": error}
    if description is not None:
        content["error_description"] = description
    return JSONResponse(
        status_code=status_code,
        content=content,
        headers=merged_headers,
    )


def _form_value(fields: dict[str, list[str]], name: str) -> str | None:
    """Liefert den ersten Wert eines Formularfelds oder ``None``."""
    values = fields.get(name)
    return values[0] if values else None


def _ensure_otel_log_handler(logger_provider: LoggerProvider) -> logging.Logger:
    """Hängt den OTel-Bridge-Handler höchstens einmal an den Frontend-Logger.

    Args:
        logger_provider: Ziel-Provider für die korrelierten LogRecords.

    Returns:
        Der konfigurierte ``calculator.frontend``-Logger.
    """
    logger = logging.getLogger(_FRONTEND_LOGGER_NAME)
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


async def _forward_otlp(
    gateway: OtelGatewayProtocol,
    signal: _OtlpSignal,
    request: Request,
    limit: int,
    bearer_token: Callable[[], Awaitable[str]],
) -> Response:
    """Validiert und leitet einen OTLP-Payload an den Collector weiter.

    Args:
        gateway: Gebundenes OTel-Gateway.
        signal: OTLP-Signal des eingehenden Requests.
        request: Eingehender Starlette-Request.
        limit: Maximal erlaubte Body-Größe in Bytes.
        bearer_token: Liefert nach erfolgreicher Prüfung das Collector-Token.

    Returns:
        Antwort mit dem Upstream-Status.

    Raises:
        HTTPException: Bei inkompatiblem Content-Type (``415``) oder zu großem
            Body (``413``); ``502``, wenn der Collector nicht erreichbar ist.
    """
    content_type = request.headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type not in _ALLOWED_OTLP_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Nur application/json oder application/x-protobuf werden unterstützt.",
        )
    body = await _read_limited_body(request, limit)
    token = await bearer_token()
    try:
        upstream = await gateway.forward_signal(signal, body, content_type, token)
    except OtelGatewayUnavailableError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Der OTel-Collector ist nicht erreichbar: {exc}",
        ) from exc
    headers = (
        {"content-encoding": upstream.content_encoding}
        if upstream.content_encoding is not None
        else None
    )
    return Response(
        status_code=upstream.status_code,
        content=upstream.body,
        headers=headers,
    )


def _prune_expired(
    windows: dict[str, tuple[float, int]],
    now: float,
    window_seconds: float,
) -> None:
    """Entfernt abgelaufene Fenster aus der Schlüsseltabelle.

    Args:
        windows: Schlüssel auf ``(Fensterstart, Zähler)`` abgebildet.
        now: Aktuelle Zeit der Limiter-Uhr.
        window_seconds: Länge des festen Fensters in Sekunden.
    """
    expired = [key for key, (start, _) in windows.items() if now - start >= window_seconds]
    for key in expired:
        del windows[key]


class OtlpRateLimiterProtocol(Protocol):
    """Minimaler Vertrag des Limiters für OTLP-Token-Minting."""

    def allow(self, key: str) -> int | None:
        """Liefert ``None`` bei Erlaubnis, sonst Retry-After-Sekunden."""
        ...


class _FixedWindowLimiter:
    """Gemeinsame Basis für feste Zeitfenster pro Schlüssel."""

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Speichert Limit, Fensterlänge und die injizierbare Uhr."""
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._clock = clock
        self._windows: dict[str, tuple[float, int]] = {}

    def allow(self, key: str) -> int | None:
        """Prüft eine Anfrage und liefert Retry-After oder ``None``."""
        now = self._clock()
        if len(self._windows) >= _MAX_TRACKED_KEYS:
            self._prune(now)
        retry_after = self._precheck(key, now)
        if retry_after is not None:
            return retry_after
        window_start, count = self._windows.get(key, (now, 0))
        if now - window_start >= self._window_seconds:
            window_start, count = now, 0
        if count >= self._max_requests:
            self._windows[key] = (window_start, count)
            return self._on_reject(key, window_start, now)
        self._windows[key] = (window_start, count + 1)
        return None

    def _precheck(self, key: str, now: float) -> int | None:
        """Prüft eine laufende Sperre; die Basis kennt keine."""
        return None

    def _on_reject(self, key: str, window_start: float, now: float) -> int:
        """Liefert die Restzeit des Fensters als Retry-After."""
        return max(1, math.ceil(window_start + self._window_seconds - now))

    def _prune(self, now: float) -> None:
        """Entfernt abgelaufene Fenster."""
        _prune_expired(self._windows, now, self._window_seconds)


class MintRateLimiter(_FixedWindowLimiter):
    """Begrenzt Token-Minting pro Schlüssel in einem festen Zeitfenster."""


class LoginRateLimiterProtocol(Protocol):
    """Minimaler Vertrag des Limiters für Login-Versuche."""

    def allow(self, key: str) -> int | None:
        """Liefert ``None`` bei Erlaubnis, sonst Retry-After-Sekunden."""
        ...

    def reset(self, key: str) -> None:
        """Löscht das Budget eines Schlüssels."""
        ...


class LoginRateLimiter(_FixedWindowLimiter):
    """Begrenzt Login-Versuche pro Schlüssel mit wachsendem Sperr-Backoff.

    Aufeinanderfolgende Sperrperioden desselben Schlüssels verdoppeln das
    Retry-After (beginnend bei der Fensterlänge) bis zur Kappung durch
    ``_MAX_BACKOFF_SECONDS``. Weitere Ablehnungen innerhalb einer laufenden
    Sperre erhöhen den Backoff nicht.
    """

    def __init__(
        self,
        max_attempts: int = 5,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Speichert Limit, Fensterlänge und die injizierbare Uhr."""
        super().__init__(max_attempts, window_seconds, clock)
        self._blocked_until: dict[str, float] = {}
        self._strikes: dict[str, int] = {}

    def _precheck(self, key: str, now: float) -> int | None:
        """Liefert die Restzeit einer laufenden Sperre oder ``None``."""
        blocked_until = self._blocked_until.get(key, 0.0)
        if blocked_until > now:
            return max(1, math.ceil(blocked_until - now))
        return None

    def _on_reject(self, key: str, window_start: float, now: float) -> int:
        """Verlängert den Backoff und liefert dessen Restzeit."""
        strikes = self._strikes.get(key, 0)
        penalty = min(self._window_seconds * 2**strikes, _MAX_BACKOFF_SECONDS)
        self._strikes[key] = strikes + 1
        self._blocked_until[key] = window_start + penalty
        return max(1, math.ceil(self._blocked_until[key] - now))

    def reset(self, key: str) -> None:
        """Löscht Zähler, Sperre und Strike-Stand eines Schlüssels."""
        self._windows.pop(key, None)
        self._blocked_until.pop(key, None)
        self._strikes.pop(key, None)

    def _prune(self, now: float) -> None:
        """Entfernt abgelaufene Fenster samt Backoff-Zustand."""
        super()._prune(now)
        expired = [key for key, until in self._blocked_until.items() if until <= now]
        for key in expired:
            del self._blocked_until[key]
            self._strikes.pop(key, None)


class AccessTokenIssuer(Protocol):
    """Minimaler Vertrag des lokalen RS256-Token-Ausstellers."""

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Stellt ein audience-gebundenes Access-Token aus."""
        ...

    def jwks(self) -> dict[str, Any]:
        """Liefert die öffentliche JWKS des Ausstellers."""
        ...


class DiscoveryIssuer(AccessTokenIssuer, Protocol):
    """Token-Aussteller, der seinen konfigurierten Issuer offenlegt."""

    @property
    def issuer(self) -> str:
        """Liefert den konfigurierten ``iss``-Wert unverändert."""
        ...


class SessionInvalidatorProtocol(Protocol):
    """Minimaler Vertrag zum Löschen aller Sessions eines Nutzers."""

    async def delete_for_user(self, user_id: int) -> None:
        """Löscht alle Sessions des Nutzers."""
        ...


@dataclass(slots=True)
class FrontendServices:
    """Veränderlicher Container für die zur Laufzeit gebundenen Randdienste."""

    soap_client: BackendSoapClientProtocol | None = None
    mq_reader: ResultStreamReaderProtocol | None = None
    recent_reader: RecentCalculationsReaderProtocol | None = None
    otel_gateway: OtelGatewayProtocol | None = None
    user_repository: UserRepositoryProtocol | None = None
    session_store: SessionStoreProtocol | None = None
    token_issuer: AccessTokenIssuer | None = None
    otlp_rate_limiter: OtlpRateLimiterProtocol | None = None
    login_rate_limiter: LoginRateLimiterProtocol | None = None
    token_exchange_rate_limiter: OtlpRateLimiterProtocol | None = None
    db_pool: asyncpg.Pool | None = None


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
                detail=f"Der Request-Body überschreitet das Limit von {limit} Bytes.",
            )

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=413,
                detail=f"Der Request-Body überschreitet das Limit von {limit} Bytes.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


async def _urlencoded_form(request: Request) -> dict[str, str]:
    """Liest einen URL-kodierten Form-Body ohne ``python-multipart``.

    Args:
        request: Eingehender Request mit ``application/x-www-form-urlencoded``.

    Returns:
        Feldnamen auf ihren letzten Wert abgebildet; leere Werte bleiben erhalten.
    """
    body = await _read_limited_body(request, _MAX_AUTH_BODY_BYTES)
    parsed = parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
    return {key: values[-1] for key, values in parsed.items() if values}


def _token_lifetime_seconds(token: str) -> int:
    """Liest die Lebensdauer aus den Claims eines selbst ausgestellten Tokens.

    Args:
        token: Kompaktes JWT des lokalen Ausstellers.

    Returns:
        Differenz aus ``exp`` und ``iat``; bei unlesbaren Claims ein Fallback.
    """
    try:
        claims = jwt.decode(token, options={"verify_signature": False})
        lifetime = int(claims["exp"]) - int(claims["iat"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        return _WORKLOAD_TOKEN_FALLBACK_TTL_SECONDS
    return lifetime if lifetime > 0 else _WORKLOAD_TOKEN_FALLBACK_TTL_SECONDS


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

    if (
        services.recent_reader is None
        or services.user_repository is None
        or services.session_store is None
    ):
        db_pool = await asyncpg.create_pool(  # pyright: ignore[reportUnknownMemberType]
            dsn=settings.database_dsn(),
            min_size=settings.database_pool_min_size,
            max_size=settings.database_pool_max_size,
            reset=reset_stateless_pg_connection,
        )
        closers.append(db_pool.close)
        services.db_pool = db_pool
        if services.recent_reader is None:
            services.recent_reader = RecentCalculationsReader(cast(DatabasePool, db_pool))
        if services.user_repository is None:
            services.user_repository = UserRepository(cast(UserPool, db_pool))
        if services.session_store is None:
            services.session_store = SessionStore(
                cast(SessionPool, db_pool),
                _SESSION_POLICY,
            )

    if services.otel_gateway is None:
        otel_http = build_otel_http_client(
            timeout=settings.otel_request_timeout,
            ca_cert_file=settings.otlp_ca_cert_file,
        )
        services.otel_gateway = OtelGateway(
            otel_http,
            traces_url=settings.otel_traces_url,
            health_url=settings.otel_health_url,
            metrics_url=settings.otel_metrics_url,
            metrics_export_url=settings.otel_metrics_export_url,
            logs_export_url=settings.otel_logs_export_url,
        )
        closers.append(otel_http.aclose)

    if services.token_issuer is None:
        services.token_issuer = TokenIssuer()

    if services.otlp_rate_limiter is None:
        services.otlp_rate_limiter = MintRateLimiter()

    if services.login_rate_limiter is None:
        services.login_rate_limiter = LoginRateLimiter()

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
    user_repository: UserRepositoryProtocol | None = None,
    session_store: SessionStoreProtocol | None = None,
    token_issuer: AccessTokenIssuer | None = None,
    otlp_rate_limiter: OtlpRateLimiterProtocol | None = None,
    login_rate_limiter: LoginRateLimiterProtocol | None = None,
    token_exchange_rate_limiter: OtlpRateLimiterProtocol | None = None,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    logger_provider: LoggerProvider | None = None,
) -> FastAPI:
    """Erzeugt die FastAPI-Anwendung des Frontend-Service.

    Args:
        settings: Laufzeiteinstellungen; ohne Angabe aus der Umgebung.
        soap_client: Optionaler SOAP-Client (Test-Injektion).
        mq_reader: Optionaler Redis-Stream-Reader (Test-Injektion).
        recent_reader: Optionaler Historien-Reader (Test-Injektion).
        otel_gateway: Optionales OTel-Gateway (Test-Injektion).
        user_repository: Optionales Nutzer-Repository (Test-Injektion).
        session_store: Optionaler Session-Store (Test-Injektion).
        token_issuer: Optionaler Token-Aussteller (Test-Injektion); sonst wird
            er beim Start der Laufzeit erzeugt.
        otlp_rate_limiter: Optionaler Minting-Limiter (Test-Injektion); sonst
            wird er beim Start der Laufzeit erzeugt.
        login_rate_limiter: Optionaler Login-Limiter (Test-Injektion); sonst
            wird er beim Start der Laufzeit erzeugt.
        token_exchange_rate_limiter: Optionaler Limiter für Token-Austausche
            (Test-Injektion); ohne Angabe wird sofort ein
            :class:`MintRateLimiter` mit Standardbudget erzeugt, damit der
            Endpunkt auch ohne Lifespan (etwa unter ``ASGITransport``) begrenzt.
        tracer_provider: Optionaler TracerProvider; sonst wird einer erzeugt.
        meter_provider: Optionaler MeterProvider; sonst wird einer erzeugt.
        logger_provider: Optionaler LoggerProvider; sonst wird einer erzeugt.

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
    owns_meter_provider = meter_provider is None
    resolved_meter_provider = meter_provider or configure_otel_metrics(
        service_name=effective_settings.service_name,
        otlp_grpc_endpoint=effective_settings.otlp_grpc_endpoint,
        enable_export=effective_settings.enable_trace_export,
    )
    owns_logger_provider = logger_provider is None
    resolved_logger_provider = logger_provider or configure_otel_logs(
        service_name=effective_settings.service_name,
        otlp_grpc_endpoint=effective_settings.otlp_grpc_endpoint,
        enable_export=effective_settings.enable_trace_export,
    )
    logger = _ensure_otel_log_handler(resolved_logger_provider)
    meter = resolved_meter_provider.get_meter(_METER_NAME)
    requests_counter: Counter = meter.create_counter(
        "calculator.frontend.requests",
        unit="1",
    )
    mq_wait_histogram: Histogram = meter.create_histogram(
        "calculator.frontend.mq_wait.duration",
        unit="ms",
    )

    services = FrontendServices(
        soap_client=soap_client,
        mq_reader=mq_reader,
        recent_reader=recent_reader,
        otel_gateway=otel_gateway,
        user_repository=user_repository,
        session_store=session_store,
        token_issuer=token_issuer,
        otlp_rate_limiter=otlp_rate_limiter,
        login_rate_limiter=login_rate_limiter,
        token_exchange_rate_limiter=token_exchange_rate_limiter or MintRateLimiter(),
    )
    owns_runtime = all(
        dependency is None
        for dependency in (
            soap_client,
            mq_reader,
            recent_reader,
            otel_gateway,
            user_repository,
            session_store,
            token_issuer,
            otlp_rate_limiter,
            login_rate_limiter,
            token_exchange_rate_limiter,
        )
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        closers: list[Callable[[], Awaitable[None]]] = []
        relay: AsyncTcpRelay | None = None
        try:
            relay = await _start_runtime(services, effective_settings, provider, closers)
            repository = services.user_repository
            if repository is not None:
                try:
                    pool = services.db_pool
                    if pool is not None and hasattr(pool, "acquire"):
                        # Erst migrieren, dann seeden: der Seed braucht die users-Tabelle.
                        async with pool.acquire() as connection:  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                            await ensure_schema_and_seed(
                                cast(MigrationConnection, connection),
                                cast(UserCreatorProtocol, repository),
                                effective_settings.seed_accounts(),
                                logger,
                            )
                    else:
                        # Ohne Pool (z. B. injiziertes Repository) bleibt es beim
                        # bisherigen Seed-Verhalten ohne Migration.
                        await seed_users(
                            cast(UserCreatorProtocol, repository),
                            effective_settings.seed_accounts(),
                            logger,
                        )
                except Exception:
                    # Ein fehlgeschlagener Seed darf den Start nicht verhindern;
                    # Passwörter und Hashes werden nicht geloggt.
                    logger.exception("Startnutzer konnten nicht angelegt werden.")
            yield
        finally:
            if relay is not None:
                await relay.stop()
            for closer in reversed(closers):
                await closer()
            if owns_provider:
                provider.shutdown()
            if owns_logger_provider:
                resolved_logger_provider.shutdown()
            if owns_meter_provider:
                resolved_meter_provider.shutdown()

    app = FastAPI(title="Verteilter Taschenrechner Frontend", lifespan=lifespan)

    if effective_settings.enable_instrumentation and owns_runtime:
        FastAPIInstrumentor.instrument_app(
            app,
            tracer_provider=provider,
            meter_provider=resolved_meter_provider,
            excluded_urls="/otel/.*,/healthz,/auth/(jwks|workload-token)",
            exclude_spans=_EXCLUDE_SPANS,
        )
        HTTPXClientInstrumentor().instrument(tracer_provider=provider)
        AsyncPGInstrumentor().instrument(tracer_provider=provider)  # pyright: ignore[reportUnknownMemberType]
        RedisInstrumentor().instrument(tracer_provider=provider)  # pyright: ignore[reportUnknownMemberType]

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Leichtgewichtiger Prozess-Liveness-Check ohne Abhängigkeiten."""
        return {"status": "ok"}

    @app.get("/auth/jwks")
    async def auth_jwks() -> dict[str, Any]:
        """Veröffentlicht die öffentlichen Signaturschlüssel des Token-Ausstellers.

        Raises:
            HTTPException: ``503``, solange kein Aussteller gebunden ist.
        """
        issuer = _require(services.token_issuer, "Token-Aussteller")
        return issuer.jwks()

    @app.get("/.well-known/openid-configuration")
    async def openid_configuration() -> dict[str, Any]:
        """Veröffentlicht die OIDC-Discovery-Metadaten des Token-Ausstellers.

        Raises:
            HTTPException: ``503``, solange kein Aussteller gebunden ist.
        """
        issuer = cast(
            DiscoveryIssuer,
            _require(services.token_issuer, "Token-Aussteller"),
        )
        base = issuer.issuer
        return {
            "issuer": base,
            "jwks_uri": f"{base}/auth/jwks",
            "token_endpoint": f"{base}/auth/workload-token",
            "grant_types_supported": [_WORKLOAD_TOKEN_GRANT_TYPE],
            "id_token_signing_alg_values_supported": ["RS256"],
        }

    @app.post("/auth/workload-token")
    async def workload_token(request: Request) -> JSONResponse:
        """Stellt OTLP-Sendern per Client-Credentials ein Collector-Token aus.

        Fehlerantworten folgen dem OAuth-Format nach RFC 6749 §5.2 und sind
        nicht zwischenspeicherbar.
        """
        client_id = effective_settings.otlp_client_id
        client_secret = effective_settings.otlp_client_secret
        if not client_id or not client_secret:
            return _oauth_error(
                503,
                "temporarily_unavailable",
                description="Die OTLP-Client-Anmeldung ist nicht konfiguriert.",
            )
        fields = await _urlencoded_form(request)
        if fields.get("grant_type") != _WORKLOAD_TOKEN_GRANT_TYPE:
            return _oauth_error(
                400,
                "invalid_request",
                description="Nur der Grant-Typ client_credentials wird unterstützt.",
            )
        provided_id = fields.get("client_id", "")
        provided_secret = fields.get("client_secret", "")
        id_matches = secrets.compare_digest(provided_id.encode(), client_id.encode())
        secret_matches = secrets.compare_digest(provided_secret.encode(), client_secret.encode())
        if not (id_matches and secret_matches):
            return _oauth_error(
                401,
                "invalid_client",
                headers=dict(_WORKLOAD_TOKEN_CHALLENGE),
                description=_WORKLOAD_TOKEN_FAILED,
            )
        issuer = _require(services.token_issuer, "Token-Aussteller")
        token = issuer.issue(
            subject=client_id,
            name=client_id,
            role="service",
            audience=_WORKLOAD_TOKEN_AUDIENCE,
            scope=_WORKLOAD_TOKEN_SCOPE,
        )
        return JSONResponse(
            status_code=200,
            content={
                "access_token": token,
                "token_type": "Bearer",
                "expires_in": _token_lifetime_seconds(token),
            },
            headers=_NO_STORE_HEADERS,
        )

    @app.post("/auth/token-exchange")
    async def token_exchange(request: Request) -> JSONResponse:
        """Tauscht ein Backend-Access-Token gegen ein verengtes calcops-Token.

        Nach erfolgreicher Prüfung von Signatur, Claims und Parametern zählt
        jeder Austausch gegen das Budget des ``sub``-Claims; ein erschöpftes
        Budget liefert ``429`` mit ``Retry-After``, ohne das bestehende
        ``400``/``401``-Verhalten zu ändern.

        Args:
            request: Form-urlencoded RFC-8693-Request.

        Returns:
            Token-Antwort oder ein einheitlicher OAuth-Fehlerbody.

        Raises:
            HTTPException: ``503``, solange kein Aussteller gebunden ist, sowie
                ``413``/``400`` bei Verstößen gegen das Body-Limit.
        """
        body = await _read_limited_body(request, _MAX_AUTH_BODY_BYTES)
        try:
            fields = parse_qs(body.decode("utf-8"), keep_blank_values=True)
        except UnicodeDecodeError:
            return _oauth_error(400, "invalid_request")
        grant_type = _form_value(fields, "grant_type")
        if grant_type is None:
            return _oauth_error(400, "invalid_request")
        if grant_type != _TOKEN_EXCHANGE_GRANT_TYPE:
            return _oauth_error(400, "unsupported_grant_type")
        issuer = _require(services.token_issuer, "Token-Aussteller")
        if not isinstance(issuer, TokenIssuer):
            return _oauth_error(
                503,
                "temporarily_unavailable",
                description="Der Token-Aussteller kann Subjekt-Tokens nicht prüfen.",
            )
        subject_token = _form_value(fields, "subject_token")
        claims: dict[str, Any] | None = None
        if subject_token:
            try:
                claims = issuer.verify_access_token(subject_token, audience="backend")
            except jwt.InvalidTokenError:
                claims = None
        if claims is None:
            return _oauth_error(401, "invalid_token")
        if _form_value(fields, "subject_token_type") != _ACCESS_TOKEN_TYPE_URN:
            return _oauth_error(400, "invalid_request")
        if _form_value(fields, "audience") != _TOKEN_EXCHANGE_AUDIENCE:
            return _oauth_error(400, "invalid_target")
        scope = _form_value(fields, "scope") or _TOKEN_EXCHANGE_SCOPE
        if scope != _TOKEN_EXCHANGE_SCOPE:
            return _oauth_error(400, "invalid_scope")
        limiter = _require(services.token_exchange_rate_limiter, "Token-Exchange-Rate-Limiter")
        retry_after = limiter.allow(str(claims["sub"]))
        if retry_after is not None:
            return _oauth_error(
                429,
                "temporarily_unavailable",
                headers={"Retry-After": str(max(1, retry_after))},
            )
        access_token = issuer.issue(
            subject=str(claims["sub"]),
            name=str(claims.get("name", "")),
            role=str(claims.get("role", "")),
            audience=_TOKEN_EXCHANGE_AUDIENCE,
            scope=_TOKEN_EXCHANGE_SCOPE,
        )
        return JSONResponse(
            status_code=200,
            content={
                "access_token": access_token,
                "issued_token_type": _ACCESS_TOKEN_TYPE_URN,
                "token_type": "Bearer",
                "expires_in": issuer.ttl_seconds,
                "scope": _TOKEN_EXCHANGE_SCOPE,
            },
            headers=_NO_STORE_HEADERS,
        )

    async def require_session(request: Request) -> SessionIdentity:
        """Lädt die Session aus dem Cookie oder antwortet mit ``401``.

        Args:
            request: Eingehender Browser-Request mit ``calc_session``-Cookie.

        Returns:
            Die geprüfte Session-Identität.

        Raises:
            HTTPException: ``503`` ohne gebundenen Store, ``401`` bei
                fehlendem oder ungültigem Cookie.
        """
        store = _require(services.session_store, "Session-Store")
        raw_id = request.cookies.get(_SESSION_COOKIE)
        if not raw_id:
            raise _unauthorized()
        identity = await store.get(raw_id)
        if identity is None:
            raise _unauthorized()
        return identity

    async def require_csrf(
        request: Request,
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> None:
        """Prüft den ``X-CSRF-Token``-Header gegen das Session-Secret.

        Args:
            request: Eingehender Browser-Request.
            session: Bereits geprüfte Session-Identität.

        Raises:
            HTTPException: ``403`` bei fehlendem oder falschem Token.
        """
        store = _require(services.session_store, "Session-Store")
        if not store.validate_csrf(request.headers.get("X-CSRF-Token"), session):
            raise HTTPException(status_code=403, detail="Das CSRF-Token ist ungültig.")

    async def require_admin(
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> SessionIdentity:
        """Erzwingt eine gültige Session mit Admin-Rolle.

        Args:
            session: Bereits geprüfte Session-Identität.

        Returns:
            Die Session-Identität der Administration.

        Raises:
            HTTPException: ``403``, wenn die Rolle nicht ``admin`` ist.
        """
        if session.role != "admin":
            raise HTTPException(
                status_code=403,
                detail="Admin-Rechte erforderlich.",
            )
        return session

    async def _invalidate_user_sessions(user_id: int) -> None:
        """Löscht alle Sessions eines Zielnutzers."""
        store = _require(services.session_store, "Session-Store")
        await cast(SessionInvalidatorProtocol, store).delete_for_user(user_id)

    async def _otlp_bearer_token(session: SessionIdentity) -> str:
        """Prüft Nutzer und Minting-Limit und stellt ein Collector-Token aus.

        Args:
            session: Bereits geprüfte Session-Identität.

        Returns:
            Kurzlebiges Token für den OTLP-Collector.

        Raises:
            HTTPException: ``401`` bei unbekanntem oder deaktiviertem Nutzer,
                ``429`` bei erschöpftem Budget, ``503`` ohne gebundenen Dienst.
        """
        repository = _require(services.user_repository, "Nutzer-Repository")
        user = await repository.get_by_id(session.user_id)
        if user is None or user.disabled:
            raise _unauthorized()
        limiter = _require(services.otlp_rate_limiter, "OTLP-Rate-Limiter")
        retry_after = limiter.allow(str(session.user_id))
        if retry_after is not None:
            raise HTTPException(
                status_code=429,
                detail="Zu viele OTLP-Anfragen.",
                headers={"Retry-After": str(max(1, retry_after))},
            )
        issuer = _require(services.token_issuer, "Token-Aussteller")
        return issuer.issue(
            subject=str(session.user_id),
            name=user.username,
            role=user.role,
            audience="otlp-collector",
        )

    async def _proxy_otlp(
        signal: _OtlpSignal,
        request: Request,
        session: SessionIdentity,
    ) -> Response:
        """Validiert den Payload und leitet ihn mit gemintetem Token weiter."""
        gateway = _require(services.otel_gateway, "OTel-Gateway")
        return await _forward_otlp(
            gateway,
            signal,
            request,
            effective_settings.max_otel_payload_bytes,
            partial(_otlp_bearer_token, session),
        )

    @app.post("/api/calculate", response_model=CalculationRecord)
    async def calculate(
        payload: CalculateApiRequest,
        session: Annotated[SessionIdentity, Depends(require_session)],
        _csrf: Annotated[None, Depends(require_csrf)],
    ) -> CalculationRecord:
        """Führt eine Berechnung über SOAP und den Redis-Stream aus."""
        soap = _require(services.soap_client, "SOAP-Client")
        mq = _require(services.mq_reader, "Redis-Stream-Reader")
        repository = _require(services.user_repository, "Nutzer-Repository")
        user = await repository.get_by_id(session.user_id)
        if user is None or user.disabled:
            raise _unauthorized()
        issuer = _require(services.token_issuer, "Token-Aussteller")
        bearer_token = issuer.issue(
            subject=str(session.user_id),
            name=user.username,
            role=user.role,
            audience="backend",
        )
        calculation_id = uuid4()
        command = SubmitCalculationCommand(
            calculation_id=calculation_id,
            operand_a=payload.operand_a,
            operator=payload.operator,
            operand_b=payload.operand_b,
        )
        logger.info(
            "Berechnungsanfrage empfangen: operator=%s calculation_id=%s",
            payload.operator,
            calculation_id,
        )
        outcome = "error"
        try:
            try:
                await soap.submit_calculation(command, bearer_token)
            except SoapClientFaultError as exc:
                outcome = "rejected"
                logger.warning(
                    "Backend hat die Berechnung abgelehnt: calculation_id=%s detail=%s",
                    calculation_id,
                    exc,
                )
                raise HTTPException(
                    status_code=422,
                    detail=f"Das Backend hat die Berechnung abgelehnt: {exc}",
                ) from exc
            except SoapServerFaultError as exc:
                retry_after = exc.retry_after if exc.retry_after is not None else 5
                logger.error(
                    "SOAP-Backend überlastet: calculation_id=%s detail=%s",
                    calculation_id,
                    exc,
                )
                raise HTTPException(
                    status_code=503,
                    detail=f"Das SOAP-Backend ist überlastet: {exc}",
                    headers={"Retry-After": str(retry_after)},
                ) from exc
            except (SoapTransportError, SoapEnvelopeError) as exc:
                logger.error(
                    "SOAP-Aufruf an das Backend fehlgeschlagen: calculation_id=%s detail=%s",
                    calculation_id,
                    exc,
                )
                raise HTTPException(
                    status_code=502,
                    detail=f"Der SOAP-Aufruf an das Backend ist fehlgeschlagen: {exc}",
                ) from exc

            mq_started = time.perf_counter()
            try:
                record = await mq.await_result(
                    calculation_id,
                    timeout_ms=effective_settings.mq_timeout_ms,
                )
            except BackendComputationError as exc:
                logger.error(
                    "Backend-Berechnung fehlgeschlagen: calculation_id=%s detail=%s",
                    calculation_id,
                    exc,
                )
                raise HTTPException(
                    status_code=502,
                    detail=f"Die Backend-Berechnung ist fehlgeschlagen: {exc}",
                ) from exc
            except ResultTimeoutError as exc:
                outcome = "timeout"
                logger.warning(
                    "Zeitüberschreitung beim Warten auf das Ergebnis: calculation_id=%s",
                    calculation_id,
                )
                raise HTTPException(
                    status_code=504,
                    detail="Beim Warten auf das Berechnungsergebnis ist eine "
                    "Zeitüberschreitung aufgetreten.",
                ) from exc
            except ResultStreamUnavailableError as exc:
                logger.error(
                    "Redis-Stream nicht erreichbar: calculation_id=%s detail=%s",
                    calculation_id,
                    exc,
                )
                raise HTTPException(
                    status_code=502,
                    detail=f"Der Redis-Stream ist nicht erreichbar: {exc}",
                ) from exc
            finally:
                mq_wait_histogram.record(
                    (time.perf_counter() - mq_started) * 1000,
                    {"operator": payload.operator},
                )

            outcome = "ok"
            logger.info(
                "Berechnungsergebnis empfangen: calculation_id=%s result=%s",
                calculation_id,
                record.result,
            )
            return record
        finally:
            requests_counter.add(
                1,
                {"operator": payload.operator, "outcome": outcome},
            )

    @app.get("/api/history")
    async def get_recent_records(
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> dict[str, list[CalculationRecord]]:
        """Liefert die für die Session sichtbare Historie aus PostgreSQL."""
        reader = _require(services.recent_reader, "Historien-Reader")
        records = await reader.fetch_history(
            role=session.role,
            owner_sub=str(session.user_id),
        )
        return {"items": records}

    @app.get("/api/results/{result_id}", response_model=CalculationRecord)
    async def get_result(
        result_id: UUID,
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> CalculationRecord:
        """Liefert einen einzelnen sichtbaren Eintrag oder eine einheitliche ``404``.

        Raises:
            HTTPException: ``404``, wenn der Eintrag unbekannt oder nicht
                sichtbar ist; die Fälle sind bewusst nicht unterscheidbar.
        """
        reader = _require(services.recent_reader, "Historien-Reader")
        record = await reader.fetch_by_id(
            result_id,
            session.role,
            str(session.user_id),
        )
        if record is None:
            raise HTTPException(
                status_code=404,
                detail="Der Eintrag wurde nicht gefunden.",
            )
        return record

    @app.post("/otel/v1/traces")
    async def proxy_otlp_traces(
        request: Request,
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> Response:
        """Leitet einen begrenzten OTLP-Trace-Payload an den Collector weiter."""
        return await _proxy_otlp("traces", request, session)

    @app.post("/otel/v1/metrics")
    async def proxy_otlp_metrics(
        request: Request,
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> Response:
        """Leitet einen begrenzten OTLP-Metrik-Payload an den Collector weiter."""
        return await _proxy_otlp("metrics", request, session)

    @app.post("/otel/v1/logs")
    async def proxy_otlp_logs(
        request: Request,
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> Response:
        """Leitet einen begrenzten OTLP-Log-Payload an den Collector weiter."""
        return await _proxy_otlp("logs", request, session)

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
            "accepted_metric_points": collector.accepted_metric_points,
            "accepted_log_records": collector.accepted_log_records,
        }
        return JSONResponse(
            status_code=200 if db_ok and mq_ok else 503,
            content=payload,
        )

    @app.post("/api/login")
    async def login(
        payload: LoginRequest,
        request: Request,
        response: Response,
    ) -> dict[str, dict[str, str]]:
        """Prüft die Credentials und setzt Session- sowie CSRF-Cookie.

        Raises:
            HTTPException: ``429`` bei erschöpftem Versuchsbudget (vor der
                Credential-Prüfung), ``401`` bei ungültigen Credentials.
        """
        repository = _require(services.user_repository, "Nutzer-Repository")
        store = _require(services.session_store, "Session-Store")
        limiter = _require(services.login_rate_limiter, "Login-Rate-Limiter")
        client_host = request.client.host if request.client is not None else "unknown"
        limiter_key = f"{client_host}|{payload.username.strip().casefold()}"
        retry_after = limiter.allow(limiter_key)
        if retry_after is not None:
            raise HTTPException(
                status_code=429,
                detail=_LOGIN_FAILED,
                headers={"Retry-After": str(max(1, retry_after))},
            )
        record = await repository.get_by_username(payload.username)
        stored_hash = record.password_hash if record is not None else _DUMMY_PASSWORD_HASH
        password_ok = verify_password(payload.password, stored_hash)
        if record is None or record.disabled or not password_ok:
            raise HTTPException(
                status_code=401,
                detail=_LOGIN_FAILED,
                headers=dict(_AUTH_CHALLENGE),
            )
        raw_id, csrf_secret = await store.create(record.user_id, record.role)
        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        secure = request.url.scheme == "https" or forwarded_proto == "https"
        response.set_cookie(
            _SESSION_COOKIE,
            raw_id,
            httponly=True,
            samesite="lax",
            path="/",
            secure=secure,
        )
        response.set_cookie(
            _CSRF_COOKIE,
            csrf_secret,
            httponly=False,
            samesite="lax",
            path="/",
            secure=secure,
        )
        limiter.reset(limiter_key)
        return {"user": {"name": record.username, "role": record.role}}

    @app.get("/api/session")
    async def read_session(
        request: Request,
        session: Annotated[SessionIdentity, Depends(require_session)],
    ) -> dict[str, dict[str, str]]:
        """Liefert Name und Rolle der angemeldeten Person."""
        repository = _require(services.user_repository, "Nutzer-Repository")
        store = _require(services.session_store, "Session-Store")
        record = await repository.get_by_id(session.user_id)
        if record is None or record.disabled:
            raw_id = request.cookies.get(_SESSION_COOKIE)
            if raw_id:
                await store.delete(raw_id)
            raise _unauthorized()
        return {"user": {"name": record.username, "role": record.role}}

    @app.post("/api/logout", status_code=204)
    async def logout(
        request: Request,
        response: Response,
        _csrf: Annotated[None, Depends(require_csrf)],
    ) -> None:
        """Beendet die Session und löscht beide Cookies."""
        store = _require(services.session_store, "Session-Store")
        raw_id = request.cookies.get(_SESSION_COOKIE)
        if raw_id:
            await store.delete(raw_id)
        response.delete_cookie(_SESSION_COOKIE, path="/")
        response.delete_cookie(_CSRF_COOKIE, path="/")

    @app.get("/api/admin/users", response_model=AdminUserListResponse)
    async def list_users(
        _admin: Annotated[SessionIdentity, Depends(require_admin)],
    ) -> AdminUserListResponse:
        """Listet alle Nutzer ohne Passwort-Hashes."""
        repository = cast(
            AdminUserRepositoryProtocol,
            _require(services.user_repository, "Nutzer-Repository"),
        )
        records = await repository.list_all()
        return AdminUserListResponse(items=[_public_user(record) for record in records])

    @app.post(
        "/api/admin/users",
        status_code=201,
        response_model=AdminUserResponse,
    )
    async def create_user(
        payload: AdminUserCreateRequest,
        _admin: Annotated[SessionIdentity, Depends(require_admin)],
        _csrf: Annotated[None, Depends(require_csrf)],
    ) -> AdminUserResponse:
        """Legt einen Nutzer mit gehashtem Passwort an."""
        repository = cast(
            AdminUserRepositoryProtocol,
            _require(services.user_repository, "Nutzer-Repository"),
        )
        record = await repository.create(
            payload.username,
            password_tools.hash_password(payload.password),
            payload.role,
        )
        if record is None:
            raise HTTPException(
                status_code=409,
                detail="Der Nutzername ist bereits vergeben.",
            )
        return _public_user(record)

    @app.patch("/api/admin/users/{user_id}", response_model=AdminUserResponse)
    async def update_user(
        user_id: int,
        payload: AdminUserUpdateRequest,
        admin: Annotated[SessionIdentity, Depends(require_admin)],
        _csrf: Annotated[None, Depends(require_csrf)],
    ) -> AdminUserResponse:
        """Ändert Rolle, Status oder Passwort eines Nutzers."""
        if user_id == admin.user_id and (
            (payload.role is not None and payload.role != "admin") or payload.disabled is True
        ):
            raise HTTPException(
                status_code=400,
                detail="Das eigene Konto kann nicht gesperrt werden.",
            )
        repository = cast(
            AdminUserRepositoryProtocol,
            _require(services.user_repository, "Nutzer-Repository"),
        )
        new_hash = (
            password_tools.hash_password(payload.password) if payload.password is not None else None
        )
        record = await repository.update(
            user_id,
            role=payload.role,
            disabled=payload.disabled,
            password_hash=new_hash,
        )
        if record is None:
            raise HTTPException(
                status_code=404,
                detail="Der Nutzer wurde nicht gefunden.",
            )
        if payload.role is not None or payload.disabled is not None or payload.password is not None:
            await _invalidate_user_sessions(user_id)
        return _public_user(record)

    @app.delete("/api/admin/users/{user_id}", status_code=204)
    async def delete_user(
        user_id: int,
        admin: Annotated[SessionIdentity, Depends(require_admin)],
        _csrf: Annotated[None, Depends(require_csrf)],
    ) -> None:
        """Löscht einen Nutzer samt seiner Sessions."""
        if user_id == admin.user_id:
            raise HTTPException(
                status_code=400,
                detail="Das eigene Konto kann nicht gelöscht werden.",
            )
        repository = cast(
            AdminUserRepositoryProtocol,
            _require(services.user_repository, "Nutzer-Repository"),
        )
        if not await repository.delete(user_id):
            raise HTTPException(
                status_code=404,
                detail="Der Nutzer wurde nicht gefunden.",
            )
        await _invalidate_user_sessions(user_id)

    return app
