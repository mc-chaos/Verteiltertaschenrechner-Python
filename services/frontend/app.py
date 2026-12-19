#!/usr/bin/env python3
# Linting: ruff check services/frontend/app.py
# Testing: pytest tests/unit/test_frontend_runtime.py tests/unit/test_frontend_auth_api.py tests/unit/test_frontend_calculate_api.py tests/unit/test_frontend_history_api.py tests/unit/test_frontend_health_api.py tests/unit/test_frontend_jwks_api.py tests/unit/test_frontend_observability.py tests/unit/test_frontend_otel_proxy.py tests/unit/test_frontend_token_exchange.py tests/unit/test_frontend_discovery.py tests/unit/test_frontend_otlp_workload_token.py tests/unit/test_frontend_self_tracing.py tests/unit/test_client_address.py
# Frameworks: ruff, pytest
"""FastAPI-Anwendung des Frontend-Service.

Die Fabrik :func:`create_frontend_app` akzeptiert für jeden Randdienst ein
optionales Protokoll. Werden keine Implementierungen injiziert, erzeugt der
Lifespan echte ``httpx``-, ``redis.asyncio``- und ``asyncpg``-Verbindungen
sowie den OTLP/gRPC-Relay. Tests injizieren Fakes und laufen ohne I/O.
"""

import asyncio
import ipaddress
import logging
import math
import secrets
import socket
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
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
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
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
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from services.frontend.auth import passwords as password_tools
from services.frontend.auth.passwords import verify_password
from services.frontend.auth.seed import ensure_schema_and_seed, seed_users
from services.frontend.auth.sessions import (
    SessionIdentity,
    SessionPolicy,
    SessionPool,
    SessionStore,
    SessionStoreProtocol,
    SessionWriteConnection,
)
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import (
    AdminUserRepositoryProtocol,
    UserCreatorProtocol,
    UserPool,
    UserRecord,
    UserRepository,
    UserRepositoryProtocol,
    UserWriteConnection,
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
    SoapAuthFaultError,
    SoapTransportError,
)
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.http_body import (
    BodyLimitExceededError,
    InvalidContentLengthError,
    read_limited_body,
)
from services.shared.migrations import MigrationConnection
from services.shared.models import (
    CalculateApiRequest,
    CalculationRecord,
    SubmitCalculationCommand,
)
from services.shared.otel import (
    AsyncTcpRelay,
    configure_otel,
    configure_otel_logs,
    configure_otel_metrics,
    ensure_otel_log_handler,
)
from services.shared.soap_protocol import (
    SoapClientFaultError,
    SoapEnvelopeError,
    SoapServerFaultError,
)
from services.shared.version import API_VERSION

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

    @field_validator("username", mode="before")
    @classmethod
    def _strip_username(cls, value: object) -> object:
        """Entfernt umgebende Leerzeichen; rein leere Namen scheitern an min_length.

        Args:
            value: Rohwert aus dem Request-Body.

        Returns:
            Getrimmter Name, sofern der Rohwert ein String ist.
        """
        return value.strip() if isinstance(value, str) else value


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


_RESOLVED_HOSTS: dict[str, set[str]] = {}


def _resolve_host(host: str) -> set[str]:
    """Löst einen Hostnamen auf alle zugehörigen IP-Adressen auf.

    Das Ergebnis wird pro Prozess zwischengespeichert, damit Anfragen nicht
    wiederholt den Namensdienst befragen. Auflösungsfehler gelten als leere
    Menge; der Aufrufer fällt dann auf die Peer-Adresse zurück.

    Args:
        host: Hostname oder IP-Literal des vertrauenswürdigen Proxys.

    Returns:
        Menge der aufgelösten IP-Adressen als Text.
    """
    cached = _RESOLVED_HOSTS.get(host)
    if cached is not None:
        return cached
    addresses: set[str] = set()
    try:
        for info in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP):
            addresses.add(str(info[4][0]))
    except OSError:
        addresses = set()
    _RESOLVED_HOSTS[host] = addresses
    return addresses


def _single_forwarded_for(request: Request) -> str | None:
    """Liefert ``X-Forwarded-For`` nur, wenn genau eine gültige IP enthalten ist.

    Mehrere Header-Zeilen, kommagetrennte Listen, leere Werte und ungültige
    IPs werden verworfen. Der Proxy setzt den Header selbst; alles andere ist
    nicht vertrauenswürdig.

    Args:
        request: Eingehender Starlette-Request.

    Returns:
        Die einzelne gültige Client-IP als Text oder ``None``.
    """
    values = request.headers.getlist("x-forwarded-for")
    if len(values) != 1:
        return None
    parts = [part.strip() for part in values[0].split(",")]
    if len(parts) != 1 or not parts[0]:
        return None
    try:
        ipaddress.ip_address(parts[0])
    except ValueError:
        return None
    return parts[0]


def client_address(
    request: Request,
    resolve_host: Callable[[str], set[str]] | None = None,
    trusted_host: str = "webui",
) -> str:
    """Bestimmt die Client-Adresse unter Vertrauen in den eigenen Proxy.

    ``X-Forwarded-For`` gilt nur, wenn die direkte Peer-Adresse zum
    vertrauenswürdigen Proxy auflöst und der Header genau eine gültige IP
    enthält. In allen anderen Fällen bleibt die Peer-Adresse maßgeblich.

    Args:
        request: Eingehender Starlette-Request.
        resolve_host: Auflöser für den Proxy-Host; ``None`` nutzt
            :func:`_resolve_host`.
        trusted_host: Hostname des vertrauenswürdigen Proxys.

    Returns:
        Client-IP als Text; ohne Peer-Adresse ``"unknown"``.
    """
    resolver = _resolve_host if resolve_host is None else resolve_host
    peer = request.client.host if request.client is not None else "unknown"
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    trusted: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    for address in resolver(trusted_host):
        try:
            trusted.add(ipaddress.ip_address(address))
        except ValueError:
            continue
    if peer_ip not in trusted:
        return peer
    forwarded = _single_forwarded_for(request)
    return forwarded if forwarded is not None else peer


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


class OtlpTokenCache:
    """Begrenzter Cache für OTLP-Collector-Tokens mit Ablauf-Marge.

    Ein Eintrag gilt bis ``Ablagezeit + TTL - Sicherheitsmarge``. Die Marge
    verhindert, dass ein Token kurz vor seinem Ablauf noch verwendet wird.
    Bei voller Kapazität werden zuerst abgelaufene Einträge entfernt, danach
    der älteste Eintrag verdrängt, damit der Speicher begrenzt bleibt.
    """

    def __init__(
        self,
        max_entries: int = _MAX_TRACKED_KEYS,
        refresh_skew_seconds: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Speichert Kapazität, Sicherheitsmarge und die injizierbare Uhr."""
        self._max_entries = max_entries
        self._refresh_skew_seconds = refresh_skew_seconds
        self._clock = clock
        self._entries: dict[str, tuple[str, float]] = {}

    def get(self, key: str) -> str | None:
        """Liefert ein noch gültiges Token oder ``None`` und räumt Abgelaufenes ab."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        token, expires_at = entry
        if self._clock() >= expires_at:
            del self._entries[key]
            return None
        return token

    def put(self, key: str, token: str, ttl_seconds: float) -> None:
        """Legt ein Token mit TTL ab und hält die Einträgezahl unter der Kapazität."""
        now = self._clock()
        expires_at = now + ttl_seconds - self._refresh_skew_seconds
        if key not in self._entries and len(self._entries) >= self._max_entries:
            expired = [stored for stored, (_, expiry) in self._entries.items() if now >= expiry]
            for stored in expired:
                del self._entries[stored]
            while len(self._entries) >= self._max_entries:
                del self._entries[next(iter(self._entries))]
        self._entries[key] = (token, expires_at)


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

    @property
    def ttl_seconds(self) -> int:
        """Liefert die Lebensdauer neu ausgestellter Tokens in Sekunden."""
        ...


class DiscoveryIssuer(AccessTokenIssuer, Protocol):
    """Token-Aussteller, der seinen konfigurierten Issuer offenlegt."""

    @property
    def issuer(self) -> str:
        """Liefert den konfigurierten ``iss``-Wert unverändert."""
        ...


class SessionInvalidatorProtocol(Protocol):
    """Minimaler Vertrag zum Löschen aller Sessions eines Nutzers."""

    async def delete_for_user(
        self,
        user_id: int,
        *,
        conn: SessionWriteConnection | None = None,
    ) -> None:
        """Löscht alle Sessions des Nutzers, optional in einer Transaktion."""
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
    otlp_token_cache: OtlpTokenCache | None = None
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
    try:
        return await read_limited_body(request, limit)
    except InvalidContentLengthError as exc:
        raise HTTPException(
            status_code=400,
            detail="Der Content-Length-Header ist ungültig.",
        ) from exc
    except BodyLimitExceededError as exc:
        raise HTTPException(
            status_code=413,
            detail=f"Der Request-Body überschreitet das Limit von {limit} Bytes.",
        ) from exc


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


async def _ensure_soap_client(
    services: FrontendServices,
    settings: FrontendSettings,
    closers: list[Callable[[], Awaitable[None]]],
) -> None:
    """Bindet den SOAP-Client samt Timeout-Konfiguration, falls nicht injiziert.

    Args:
        services: Container, dessen fehlender SOAP-Client gebunden wird.
        settings: Laufzeitkonfiguration für URL und Timeouts.
        closers: Wird um das Schließen des HTTP-Clients ergänzt.
    """
    if services.soap_client is not None:
        return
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


async def _ensure_mq_reader(
    services: FrontendServices,
    settings: FrontendSettings,
    provider: TracerProvider,
    closers: list[Callable[[], Awaitable[None]]],
) -> None:
    """Bindet den Redis-Stream-Reader, falls nicht injiziert.

    Args:
        services: Container, dessen fehlender MQ-Reader gebunden wird.
        settings: Laufzeitkonfiguration für Redis-URL und Pool-Größe.
        provider: TracerProvider für den Reader.
        closers: Wird um das Schließen des Redis-Clients ergänzt.
    """
    if services.mq_reader is not None:
        return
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


async def _ensure_database_services(
    services: FrontendServices,
    settings: FrontendSettings,
    closers: list[Callable[[], Awaitable[None]]],
) -> None:
    """Bindet den DB-Pool und die davon abhängigen Dienste, falls nötig.

    Args:
        services: Container, dessen fehlende DB-Dienste gebunden werden.
        settings: Laufzeitkonfiguration für DSN und Pool-Größen.
        closers: Wird um das Schließen des Pools ergänzt.
    """
    if (
        services.recent_reader is not None
        and services.user_repository is not None
        and services.session_store is not None
    ):
        return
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


async def _ensure_otel_gateway(
    services: FrontendServices,
    settings: FrontendSettings,
    closers: list[Callable[[], Awaitable[None]]],
) -> None:
    """Bindet das OTel-Gateway samt HTTP-Client, falls nicht injiziert.

    Args:
        services: Container, dessen fehlendes Gateway gebunden wird.
        settings: Laufzeitkonfiguration für URLs, Timeout und CA-Datei.
        closers: Wird um das Schließen des HTTP-Clients ergänzt.
    """
    if services.otel_gateway is not None:
        return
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


def _ensure_security_services(services: FrontendServices) -> None:
    """Bindet Token-Aussteller und Rate-Limiter, falls nicht injiziert.

    Args:
        services: Container, dessen fehlende Sicherheitsdienste gebunden werden.
    """
    if services.token_issuer is None:
        services.token_issuer = TokenIssuer()
    if services.otlp_rate_limiter is None:
        services.otlp_rate_limiter = MintRateLimiter()
    if services.login_rate_limiter is None:
        services.login_rate_limiter = LoginRateLimiter()


async def _start_relay(settings: FrontendSettings) -> AsyncTcpRelay | None:
    """Startet den OTLP/gRPC-Relay, sofern in den Einstellungen aktiviert.

    Args:
        settings: Laufzeitkonfiguration für Listen- und Ziel-Adresse.

    Returns:
        Der gestartete Relay oder ``None``, wenn ``enable_grpc_relay`` aus ist.
    """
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
    await _ensure_soap_client(services, settings, closers)
    await _ensure_mq_reader(services, settings, provider, closers)
    await _ensure_database_services(services, settings, closers)
    await _ensure_otel_gateway(services, settings, closers)
    _ensure_security_services(services)
    return await _start_relay(settings)


@dataclass(slots=True)
class _OtelRuntime:
    """Gebündelte OpenTelemetry-Provider und die daraus abgeleiteten Instrumente."""

    tracer_provider: TracerProvider
    meter_provider: MeterProvider
    logger_provider: LoggerProvider
    logger: logging.Logger
    requests_counter: Counter
    mq_wait_histogram: Histogram
    owns_tracer: bool
    owns_meter: bool
    owns_logger: bool


def _configure_runtime(
    settings: FrontendSettings,
    tracer_provider: TracerProvider | None,
    meter_provider: MeterProvider | None,
    logger_provider: LoggerProvider | None,
) -> _OtelRuntime:
    """Erzeugt fehlende OTel-Provider und die daraus abgeleiteten Instrumente.

    Args:
        settings: Laufzeitkonfiguration für Service-Name und OTLP-Ziel.
        tracer_provider: Optionaler TracerProvider; sonst wird einer erzeugt.
        meter_provider: Optionaler MeterProvider; sonst wird einer erzeugt.
        logger_provider: Optionaler LoggerProvider; sonst wird einer erzeugt.

    Returns:
        Gebündelte Provider samt Logger, Zählern und Besitz-Flags.
    """
    resolved_tracer = (
        tracer_provider
        if tracer_provider is not None
        else configure_otel(
            settings.service_name,
            settings.otlp_grpc_endpoint if settings.enable_trace_export else None,
            enable_export=settings.enable_trace_export,
        )
    )
    resolved_meter = meter_provider or configure_otel_metrics(
        service_name=settings.service_name,
        otlp_grpc_endpoint=settings.otlp_grpc_endpoint,
        enable_export=settings.enable_trace_export,
    )
    resolved_logger = logger_provider or configure_otel_logs(
        service_name=settings.service_name,
        otlp_grpc_endpoint=settings.otlp_grpc_endpoint,
        enable_export=settings.enable_trace_export,
    )
    logger = ensure_otel_log_handler(_FRONTEND_LOGGER_NAME, resolved_logger)
    meter = resolved_meter.get_meter(_METER_NAME)
    return _OtelRuntime(
        tracer_provider=resolved_tracer,
        meter_provider=resolved_meter,
        logger_provider=resolved_logger,
        logger=logger,
        requests_counter=meter.create_counter("calculator.frontend.requests", unit="1"),
        mq_wait_histogram=meter.create_histogram(
            "calculator.frontend.mq_wait.duration",
            unit="ms",
        ),
        owns_tracer=tracer_provider is None,
        owns_meter=meter_provider is None,
        owns_logger=logger_provider is None,
    )


async def _seed_startup_users(
    services: FrontendServices,
    settings: FrontendSettings,
    logger: logging.Logger,
) -> None:
    """Legt Startnutzer an; ein Fehler darf den Start nicht verhindern.

    Args:
        services: Container mit Repository und optionalem DB-Pool.
        settings: Laufzeitkonfiguration für die Seed-Konten.
        logger: Logger für Fehler ohne Passwörter oder Hashes.
    """
    repository = services.user_repository
    if repository is None:
        return
    try:
        pool = services.db_pool
        if pool is not None and hasattr(pool, "acquire"):
            # Erst migrieren, dann seeden: der Seed braucht die users-Tabelle.
            async with pool.acquire() as connection:  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
                await ensure_schema_and_seed(
                    cast(MigrationConnection, connection),
                    cast(UserCreatorProtocol, repository),
                    settings.seed_accounts(),
                    logger,
                )
        else:
            # Ohne Pool (z. B. injiziertes Repository) bleibt es beim
            # bisherigen Seed-Verhalten ohne Migration.
            await seed_users(
                cast(UserCreatorProtocol, repository),
                settings.seed_accounts(),
                logger,
            )
    except Exception:
        # Ein fehlgeschlagener Seed darf den Start nicht verhindern;
        # Passwörter und Hashes werden nicht geloggt.
        logger.exception("Startnutzer konnten nicht angelegt werden.")


def _build_lifespan(
    services: FrontendServices,
    settings: FrontendSettings,
    runtime: _OtelRuntime,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Erzeugt den Lifespan-Handler, der Randdienste startet und wieder schließt.

    Args:
        services: Container mit den gebundenen Randdiensten.
        settings: Laufzeitkonfiguration für Relay und Seed-Konten.
        runtime: OTel-Laufzeit für Tracing-Provider und Logger.

    Returns:
        Asynccontextmanager für ``FastAPI(lifespan=...)``.
    """

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
        """Startet die Randdienste beim Hochfahren und räumt sie beim Stoppen ab."""
        closers: list[Callable[[], Awaitable[None]]] = []
        relay: AsyncTcpRelay | None = None
        try:
            relay = await _start_runtime(
                services,
                settings,
                runtime.tracer_provider,
                closers,
            )
            # Best effort: ein Fehler beim Aufräumen darf den Start nicht verhindern.
            # Stores ohne Bereinigungsmethode werden übersprungen.
            purge = getattr(services.session_store, "purge_expired", None)
            if purge is not None:
                try:
                    await purge()
                except Exception:
                    runtime.logger.exception("Abgelaufene Sessions konnten nicht bereinigt werden.")
            await _seed_startup_users(services, settings, runtime.logger)
            yield
        finally:
            if relay is not None:
                await relay.stop()
            for closer in reversed(closers):
                await closer()
            if runtime.owns_tracer:
                runtime.tracer_provider.shutdown()
            if runtime.owns_logger:
                runtime.logger_provider.shutdown()
            if runtime.owns_meter:
                runtime.meter_provider.shutdown()

    return lifespan


def _instrument_app(app: FastAPI, runtime: _OtelRuntime) -> None:
    """Instrumentiert FastAPI und die verwendeten Clients mit OpenTelemetry.

    Args:
        app: Zu instrumentierende Anwendung.
        runtime: OTel-Laufzeit mit Tracer- und Meter-Provider.
    """
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=runtime.tracer_provider,
        meter_provider=runtime.meter_provider,
        excluded_urls="/otel/.*,/healthz,/auth/(jwks|workload-token)",
        exclude_spans=_EXCLUDE_SPANS,
    )
    HTTPXClientInstrumentor().instrument(tracer_provider=runtime.tracer_provider)
    AsyncPGInstrumentor().instrument(tracer_provider=runtime.tracer_provider)  # pyright: ignore[reportUnknownMemberType]
    RedisInstrumentor().instrument(tracer_provider=runtime.tracer_provider)  # pyright: ignore[reportUnknownMemberType]


def _services_of(request: Request) -> FrontendServices:
    """Liefert den Dienstcontainer aus dem App-State."""
    return cast(FrontendServices, request.app.state.services)


def _settings_of(request: Request) -> FrontendSettings:
    """Liefert die Laufzeiteinstellungen aus dem App-State."""
    return cast(FrontendSettings, request.app.state.settings)


def _runtime_of(request: Request) -> _OtelRuntime:
    """Liefert die OTel-Laufzeit aus dem App-State."""
    return cast(_OtelRuntime, request.app.state.runtime)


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
    store = _require(_services_of(request).session_store, "Session-Store")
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
    store = _require(_services_of(request).session_store, "Session-Store")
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


async def _invalidate_user_sessions(
    services: FrontendServices,
    user_id: int,
    *,
    conn: SessionWriteConnection | None = None,
) -> None:
    """Löscht alle Sessions eines Zielnutzers, optional in einer Transaktion."""
    store = _require(services.session_store, "Session-Store")
    await cast(SessionInvalidatorProtocol, store).delete_for_user(user_id, conn=conn)


@asynccontextmanager
async def _user_change_transaction(
    services: FrontendServices,
) -> AsyncGenerator[asyncpg.Connection | None, None]:
    """Öffnet für Nutzeränderungen eine Transaktion, sofern ein Pool gebunden ist.

    Args:
        services: Container mit optionalem DB-Pool.

    Yields:
        Die Transaktionsverbindung oder ``None`` ohne Pool (etwa bei
        injizierten Fakes in Tests).
    """
    pool = services.db_pool
    if pool is None:
        yield None
        return
    async with (
        pool.acquire() as conn,  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        conn.transaction(),  # pyright: ignore[reportUnknownMemberType]
    ):
        yield cast(asyncpg.Connection, conn)


public_router = APIRouter()


@public_router.get("/healthz")
async def healthz() -> dict[str, str]:
    """Leichtgewichtiger Prozess-Liveness-Check ohne Abhängigkeiten."""
    return {"status": "ok"}


@public_router.get("/auth/jwks")
async def auth_jwks(request: Request) -> dict[str, Any]:
    """Veröffentlicht die öffentlichen Signaturschlüssel des Token-Ausstellers.

    Raises:
        HTTPException: ``503``, solange kein Aussteller gebunden ist.
    """
    issuer = _require(_services_of(request).token_issuer, "Token-Aussteller")
    return issuer.jwks()


@public_router.get("/.well-known/openid-configuration")
async def openid_configuration(request: Request) -> dict[str, Any]:
    """Veröffentlicht die OIDC-Discovery-Metadaten des Token-Ausstellers.

    Raises:
        HTTPException: ``503``, solange kein Aussteller gebunden ist.
    """
    issuer = cast(
        DiscoveryIssuer,
        _require(_services_of(request).token_issuer, "Token-Aussteller"),
    )
    base = issuer.issuer
    return {
        "issuer": base,
        "jwks_uri": f"{base}/auth/jwks",
        "token_endpoint": f"{base}/auth/workload-token",
        "grant_types_supported": [_WORKLOAD_TOKEN_GRANT_TYPE],
        "id_token_signing_alg_values_supported": ["RS256"],
    }


@public_router.post("/auth/workload-token")
async def workload_token(request: Request) -> JSONResponse:
    """Stellt OTLP-Sendern per Client-Credentials ein Collector-Token aus.

    Fehlerantworten folgen dem OAuth-Format nach RFC 6749 §5.2 und sind
    nicht zwischenspeicherbar.
    """
    settings = _settings_of(request)
    client_id = settings.otlp_client_id
    client_secret = settings.otlp_client_secret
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
    previous_secret = settings.otlp_client_secret_previous
    if previous_secret:
        previous_matches = secrets.compare_digest(
            provided_secret.encode(), previous_secret.encode()
        )
        secret_matches = secret_matches or previous_matches
    if not (id_matches and secret_matches):
        return _oauth_error(
            401,
            "invalid_client",
            headers=dict(_WORKLOAD_TOKEN_CHALLENGE),
            description=_WORKLOAD_TOKEN_FAILED,
        )
    issuer = _require(_services_of(request).token_issuer, "Token-Aussteller")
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
            "expires_in": issuer.ttl_seconds,
        },
        headers=_NO_STORE_HEADERS,
    )


token_exchange_router = APIRouter()


@token_exchange_router.post("/auth/token-exchange")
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
    issuer = _require(_services_of(request).token_issuer, "Token-Aussteller")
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
    limiter = _require(
        _services_of(request).token_exchange_rate_limiter,
        "Token-Exchange-Rate-Limiter",
    )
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


calculation_router = APIRouter()


@calculation_router.post("/api/calculate", response_model=CalculationRecord)
async def calculate(
    payload: CalculateApiRequest,
    request: Request,
    session: Annotated[SessionIdentity, Depends(require_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> CalculationRecord:
    """Führt eine Berechnung über SOAP und den Redis-Stream aus."""
    services = _services_of(request)
    settings = _settings_of(request)
    runtime = _runtime_of(request)
    soap = _require(services.soap_client, "SOAP-Client")
    mq = _require(services.mq_reader, "Redis-Stream-Reader")
    issuer = _require(services.token_issuer, "Token-Aussteller")
    bearer_token = issuer.issue(
        subject=str(session.user_id),
        name=session.username,
        role=session.role,
        audience="backend",
    )
    calculation_id = uuid4()
    command = SubmitCalculationCommand(
        calculation_id=calculation_id,
        operand_a=payload.operand_a,
        operator=payload.operator,
        operand_b=payload.operand_b,
    )
    runtime.logger.info(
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
            runtime.logger.warning(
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
            runtime.logger.error(
                "SOAP-Backend überlastet: calculation_id=%s detail=%s",
                calculation_id,
                exc,
            )
            raise HTTPException(
                status_code=503,
                detail=f"Das SOAP-Backend ist überlastet: {exc}",
                headers={"Retry-After": str(retry_after)},
            ) from exc
        except SoapAuthFaultError as exc:
            runtime.logger.error(
                "SOAP-Backend hat das Dienst-Token abgelehnt: calculation_id=%s detail=%s",
                calculation_id,
                exc,
            )
            raise HTTPException(
                status_code=502,
                detail=f"Der SOAP-Aufruf an das Backend ist fehlgeschlagen: {exc}",
            ) from exc
        except (SoapTransportError, SoapEnvelopeError) as exc:
            runtime.logger.error(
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
                timeout_ms=settings.mq_timeout_ms,
            )
        except BackendComputationError as exc:
            runtime.logger.error(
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
            runtime.logger.warning(
                "Zeitüberschreitung beim Warten auf das Ergebnis: calculation_id=%s",
                calculation_id,
            )
            raise HTTPException(
                status_code=504,
                detail="Beim Warten auf das Berechnungsergebnis ist eine "
                "Zeitüberschreitung aufgetreten.",
            ) from exc
        except ResultStreamUnavailableError as exc:
            runtime.logger.error(
                "Redis-Stream nicht erreichbar: calculation_id=%s detail=%s",
                calculation_id,
                exc,
            )
            raise HTTPException(
                status_code=502,
                detail=f"Der Redis-Stream ist nicht erreichbar: {exc}",
            ) from exc
        finally:
            runtime.mq_wait_histogram.record(
                (time.perf_counter() - mq_started) * 1000,
                {"operator": payload.operator},
            )

        outcome = "ok"
        runtime.logger.info(
            "Berechnungsergebnis empfangen: calculation_id=%s result=%s",
            calculation_id,
            record.result,
        )
        return record
    finally:
        runtime.requests_counter.add(
            1,
            {"operator": payload.operator, "outcome": outcome},
        )


@calculation_router.get("/api/history")
async def get_recent_records(
    request: Request,
    session: Annotated[SessionIdentity, Depends(require_session)],
) -> dict[str, list[CalculationRecord]]:
    """Liefert die für die Session sichtbare Historie aus PostgreSQL."""
    reader = _require(_services_of(request).recent_reader, "Historien-Reader")
    records = await reader.fetch_history(
        role=session.role,
        owner_sub=str(session.user_id),
    )
    return {"items": records}


@calculation_router.get("/api/results/{result_id}", response_model=CalculationRecord)
async def get_result(
    result_id: UUID,
    request: Request,
    session: Annotated[SessionIdentity, Depends(require_session)],
) -> CalculationRecord:
    """Liefert einen einzelnen sichtbaren Eintrag oder eine einheitliche ``404``.

    Raises:
        HTTPException: ``404``, wenn der Eintrag unbekannt oder nicht
            sichtbar ist; die Fälle sind bewusst nicht unterscheidbar.
    """
    reader = _require(_services_of(request).recent_reader, "Historien-Reader")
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


otlp_router = APIRouter()


async def _otlp_bearer_token(request: Request, session: SessionIdentity) -> str:
    """Prüft das Minting-Limit und stellt ein Collector-Token aus.

    Die Session-Abfrage hat Nutzer und Rolle bereits geladen; hier ist kein
    weiterer Datenbankzugriff nötig.

    Args:
        request: Eingehender OTLP-Request der angemeldeten Session.
        session: Bereits geprüfte Session-Identität.

    Returns:
        Kurzlebiges Token für den OTLP-Collector.

    Raises:
        HTTPException: ``429`` bei erschöpftem Budget, ``503`` ohne
            gebundenen Dienst.
    """
    services = _services_of(request)
    cache = _require(services.otlp_token_cache, "OTLP-Token-Cache")
    key = str(session.user_id)
    cached = cache.get(key)
    if cached is not None:
        return cached
    limiter = _require(services.otlp_rate_limiter, "OTLP-Rate-Limiter")
    retry_after = limiter.allow(key)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Zu viele OTLP-Anfragen.",
            headers={"Retry-After": str(max(1, retry_after))},
        )
    issuer = _require(services.token_issuer, "Token-Aussteller")
    token = issuer.issue(
        subject=key,
        name=session.username,
        role=session.role,
        audience="otlp-collector",
    )
    cache.put(key, token, ttl_seconds=issuer.ttl_seconds)
    return token


async def _proxy_otlp(
    signal: _OtlpSignal,
    request: Request,
    session: SessionIdentity,
) -> Response:
    """Validiert den Payload und leitet ihn mit gemintetem Token weiter."""
    gateway = _require(_services_of(request).otel_gateway, "OTel-Gateway")
    return await _forward_otlp(
        gateway,
        signal,
        request,
        _settings_of(request).max_otel_payload_bytes,
        partial(_otlp_bearer_token, request, session),
    )


@otlp_router.post("/otel/v1/traces")
async def proxy_otlp_traces(
    request: Request,
    session: Annotated[SessionIdentity, Depends(require_session)],
) -> Response:
    """Leitet einen begrenzten OTLP-Trace-Payload an den Collector weiter."""
    return await _proxy_otlp("traces", request, session)


@otlp_router.post("/otel/v1/metrics")
async def proxy_otlp_metrics(
    request: Request,
    session: Annotated[SessionIdentity, Depends(require_session)],
) -> Response:
    """Leitet einen begrenzten OTLP-Metrik-Payload an den Collector weiter."""
    return await _proxy_otlp("metrics", request, session)


@otlp_router.post("/otel/v1/logs")
async def proxy_otlp_logs(
    request: Request,
    session: Annotated[SessionIdentity, Depends(require_session)],
) -> Response:
    """Leitet einen begrenzten OTLP-Log-Payload an den Collector weiter."""
    return await _proxy_otlp("logs", request, session)


health_router = APIRouter()


@health_router.get("/api/health")
async def health(request: Request) -> JSONResponse:
    """Prüft DB, Redis und Collector parallel und meldet Readiness-Details."""
    services = _services_of(request)

    async def db_probe() -> bool:
        """Meldet den Datenbank-Status ohne den Gesamtcheck zu blockieren."""
        return await services.recent_reader.ping() if services.recent_reader is not None else False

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
        "accepted_spans_by_receiver": collector.accepted_spans_by_receiver,
        "failed_spans": collector.failed_spans,
        "refused_spans": collector.refused_spans,
        "accepted_metric_points": collector.accepted_metric_points,
        "accepted_log_records": collector.accepted_log_records,
    }
    return JSONResponse(
        status_code=200 if db_ok and mq_ok else 503,
        content=payload,
    )


session_router = APIRouter()


@session_router.post("/api/login")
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
    services = _services_of(request)
    settings = _settings_of(request)
    repository = _require(services.user_repository, "Nutzer-Repository")
    store = _require(services.session_store, "Session-Store")
    limiter = _require(services.login_rate_limiter, "Login-Rate-Limiter")
    client_host = client_address(request, trusted_host=settings.trusted_proxy_host)
    limiter_key = f"{client_host}|{payload.username.strip().casefold()}"
    retry_after = limiter.allow(limiter_key)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail=_LOGIN_FAILED,
            headers={"Retry-After": str(max(1, retry_after))},
        )
    record = await repository.get_by_username(payload.username.strip().lower())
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


@session_router.get("/api/session")
async def read_session(
    session: Annotated[SessionIdentity, Depends(require_session)],
) -> dict[str, dict[str, str]]:
    """Liefert Name und Rolle der angemeldeten Person aus der Session-Abfrage."""
    return {"user": {"name": session.username, "role": session.role}}


@session_router.post("/api/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    _csrf: Annotated[None, Depends(require_csrf)],
) -> None:
    """Beendet die Session und löscht beide Cookies."""
    store = _require(_services_of(request).session_store, "Session-Store")
    raw_id = request.cookies.get(_SESSION_COOKIE)
    if raw_id:
        await store.delete(raw_id)
    response.delete_cookie(_SESSION_COOKIE, path="/")
    response.delete_cookie(_CSRF_COOKIE, path="/")


admin_router = APIRouter()


@admin_router.get("/api/admin/users", response_model=AdminUserListResponse)
async def list_users(
    request: Request,
    _admin: Annotated[SessionIdentity, Depends(require_admin)],
) -> AdminUserListResponse:
    """Listet alle Nutzer ohne Passwort-Hashes."""
    repository = cast(
        AdminUserRepositoryProtocol,
        _require(_services_of(request).user_repository, "Nutzer-Repository"),
    )
    records = await repository.list_all()
    return AdminUserListResponse(items=[_public_user(record) for record in records])


@admin_router.post(
    "/api/admin/users",
    status_code=201,
    response_model=AdminUserResponse,
)
async def create_user(
    payload: AdminUserCreateRequest,
    request: Request,
    _admin: Annotated[SessionIdentity, Depends(require_admin)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> AdminUserResponse:
    """Legt einen Nutzer mit gehashtem Passwort an."""
    repository = cast(
        AdminUserRepositoryProtocol,
        _require(_services_of(request).user_repository, "Nutzer-Repository"),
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


@admin_router.patch("/api/admin/users/{user_id}", response_model=AdminUserResponse)
async def update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    request: Request,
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
    services = _services_of(request)
    repository = cast(
        AdminUserRepositoryProtocol,
        _require(services.user_repository, "Nutzer-Repository"),
    )
    new_hash = (
        password_tools.hash_password(payload.password) if payload.password is not None else None
    )
    async with _user_change_transaction(services) as conn:
        record = await repository.update(
            user_id,
            role=payload.role,
            disabled=payload.disabled,
            password_hash=new_hash,
            conn=cast(UserWriteConnection | None, conn),
        )
        if record is None:
            raise HTTPException(
                status_code=404,
                detail="Der Nutzer wurde nicht gefunden.",
            )
        if payload.role is not None or payload.disabled is not None or payload.password is not None:
            await _invalidate_user_sessions(
                services,
                user_id,
                conn=cast(SessionWriteConnection | None, conn),
            )
    return _public_user(record)


@admin_router.delete("/api/admin/users/{user_id}", status_code=204)
async def delete_user(
    user_id: int,
    request: Request,
    admin: Annotated[SessionIdentity, Depends(require_admin)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> None:
    """Löscht einen Nutzer samt seiner Sessions."""
    if user_id == admin.user_id:
        raise HTTPException(
            status_code=400,
            detail="Das eigene Konto kann nicht gelöscht werden.",
        )
    services = _services_of(request)
    repository = cast(
        AdminUserRepositoryProtocol,
        _require(services.user_repository, "Nutzer-Repository"),
    )
    async with _user_change_transaction(services) as conn:
        if not await repository.delete(
            user_id,
            conn=cast(UserWriteConnection | None, conn),
        ):
            raise HTTPException(
                status_code=404,
                detail="Der Nutzer wurde nicht gefunden.",
            )
        await _invalidate_user_sessions(
            services,
            user_id,
            conn=cast(SessionWriteConnection | None, conn),
        )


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
    otlp_token_cache: OtlpTokenCache | None = None,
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
        otlp_token_cache: Optionaler Cache für Collector-Tokens
            (Test-Injektion); ohne Angabe wird sofort ein begrenzter Cache mit
            monotoner Uhr und Sicherheitsmarge erzeugt.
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
    runtime = _configure_runtime(
        effective_settings,
        tracer_provider,
        meter_provider,
        logger_provider,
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
        otlp_token_cache=otlp_token_cache or OtlpTokenCache(),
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
    app = FastAPI(
        title="Verteilter Taschenrechner Frontend",
        version=API_VERSION,
        lifespan=_build_lifespan(services, effective_settings, runtime),
    )
    app.state.services = services
    app.state.settings = effective_settings
    app.state.runtime = runtime
    if effective_settings.enable_instrumentation and owns_runtime:
        _instrument_app(app, runtime)
    app.include_router(public_router)
    app.include_router(token_exchange_router)
    app.include_router(calculation_router)
    app.include_router(otlp_router)
    app.include_router(health_router)
    app.include_router(session_router)
    app.include_router(admin_router)
    return app
