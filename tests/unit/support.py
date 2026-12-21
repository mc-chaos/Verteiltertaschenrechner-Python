#!/usr/bin/env python3
# Linting: ruff check tests/unit/support.py
# Testing: pytest tests/unit
# Frameworks: ruff, pytest
"""Gemeinsame Fakes und Helfer für die Unit-Tests.

Die Module unter ``tests/unit`` importieren hier die mehrfach identisch
definierten Test-Doubles und Hilfsfunktionen, statt sie je Datei zu
duplizieren.
"""

from __future__ import annotations

import hmac
from functools import cache
from typing import Any, NoReturn, cast
from uuid import UUID

import grpc
import httpx
from fastapi import FastAPI
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import UserRecord
from services.frontend.config import FrontendSettings
from services.frontend.grpc_client import BackendGrpcClientProtocol
from services.frontend.otel_gateway import CollectorStatus, OtlpForwardResult
from services.shared.models import CalculationRecord, SubmitCalculationCommand

ISSUER = "http://frontend:8000"
SESSION_COOKIE = "calc_session"
CSRF_TOKEN = "csrf-secret"
DEFAULT_USER_ID = 7
TEST_TIMEOUT_MS = 1234


class FakeServicerContext(grpc.aio.ServicerContext[Any, Any]):
    """Minimaler ``grpc.aio.ServicerContext`` für direkte Servicer-Aufrufe."""

    def __init__(self, metadata: tuple[tuple[str, str], ...] = ()) -> None:
        """Speichert die eingehende Metadata."""
        self._metadata = metadata
        self.status_code: grpc.StatusCode | None = None
        self.status_details: str | None = None
        self.sent_trailing_metadata: tuple[tuple[str, bytes], ...] | None = None

    def invocation_metadata(self) -> Any:
        """Liefert die eingehende Metadata."""
        return self._metadata

    def set_code(self, code: grpc.StatusCode) -> None:
        """Zeichnet den Statuscode auf."""
        self.status_code = code

    def set_details(self, details: str) -> None:
        """Zeichnet die Fehlerbeschreibung auf."""
        self.status_details = details

    def set_trailing_metadata(self, trailing_metadata: Any) -> None:
        """Zeichnet die Trailing-Metadata auf."""
        self.sent_trailing_metadata = tuple(trailing_metadata)

    async def abort(
        self,
        code: grpc.StatusCode,
        details: str = "",
        trailing_metadata: Any = (),
    ) -> NoReturn:
        """Zeichnet den Abbruch auf und beendet den Aufruf wie das echte gRPC."""
        self.set_code(code)
        self.set_details(details)
        self.set_trailing_metadata(trailing_metadata)
        raise RuntimeError(details)

    async def abort_with_status(self, status: grpc.Status) -> NoReturn:
        """Bricht mit einem vollständigen Status ab."""
        raise RuntimeError(status.details)

    def auth_context(self) -> dict[str, list[bytes]]:
        """Liefert einen leeren Auth-Kontext."""
        return {}

    def disable_next_message_compression(self) -> None:
        """Ignoriert die Kompressionseinstellung."""

    def peer(self) -> str:
        """Liefert eine feste Peer-Beschreibung."""
        return "fake-peer"

    def peer_identities(self) -> None:
        """Meldet keine Peer-Identitäten."""
        return None

    def peer_identity_key(self) -> None:
        """Meldet keinen Peer-Identitätsschlüssel."""
        return None

    async def read(self) -> Any:
        """Unterstützt kein Streaming."""
        raise NotImplementedError

    async def send_initial_metadata(self, initial_metadata: Any) -> None:
        """Ignoriert Initial-Metadata."""

    def set_compression(self, compression: grpc.Compression) -> None:
        """Ignoriert die Kompressionseinstellung."""

    async def write(self, message: Any) -> None:
        """Ignoriert Streaming-Nachrichten."""


class FakeClock:
    """Steuerbare Uhr in Sekunden für deterministische Zeitfenstertests."""

    def __init__(self, now: float = 1000.0) -> None:
        """Startet die Uhr bei einem festen Zeitpunkt."""
        self.now = now

    def __call__(self) -> float:
        """Liefert die aktuelle Fake-Zeit."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Verschiebt die Uhr um die angegebenen Sekunden."""
        self.now += seconds


class FakeRateLimiter:
    """Ersatz für den Minting-Limiter mit konfigurierbarer Entscheidung."""

    def __init__(self, retry_after: int | None = None) -> None:
        """Speichert die Limiter-Antwort und initialisiert das Schlüsselprotokoll."""
        self.retry_after = retry_after
        self.keys: list[str] = []

    def allow(self, key: str) -> int | None:
        """Zeichnet den Schlüssel auf und liefert ``None`` oder Retry-After."""
        self.keys.append(key)
        return self.retry_after


def settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und Instrumentierung."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
    )


@cache
def issuer(*, issuer: str = ISSUER, ttl_seconds: int = 60) -> TokenIssuer:
    """Liefert den Test-Aussteller je Konfiguration einmalig (RSA-Erzeugung ist teuer)."""
    return TokenIssuer(issuer=issuer, ttl_seconds=ttl_seconds)


def json_body(response: httpx.Response) -> dict[str, Any]:
    """Liefert den JSON-Body als Objekt."""
    return cast(dict[str, Any], response.json())


def metric_points(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """Sammelt alle Datenpunkte einer Metrik aus einem In-Memory-Reader."""
    points: list[Any] = []
    data = reader.get_metrics_data()
    if data is None:
        return points
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    points.extend(cast(Any, metric.data).data_points)
    return points


def record(
    calculation_id: UUID,
    *,
    created_at: str = "2026-01-01T00:00:00+00:00",
    result: str = "50",
) -> CalculationRecord:
    """Erzeugt einen gültigen Persistenzdatensatz für Fakes."""
    return CalculationRecord(
        calculation_id=calculation_id,
        operand_a="12.5",
        operator="*",
        operand_b="4",
        result=result,
        created_at=created_at,
    )


class FakeGrpcClient:
    """Ersatz für :class:`BackendGrpcClient` mit aufzeichnenden Aufrufen."""

    def __init__(
        self,
        error: Exception | None = None,
        *,
        accepted_id: str | None = None,
    ) -> None:
        """Speichert den optionalen Fehler und die bestätigte ID."""
        self.error = error
        self.accepted_id = accepted_id
        self.commands: list[SubmitCalculationCommand] = []
        self.bearer_tokens: list[str] = []

    async def submit_calculation(
        self,
        cmd: SubmitCalculationCommand,
        bearer_token: str,
    ) -> str:
        """Zeichnet Auftrag und Bearer-Token auf und löst optional den Fehler aus."""
        self.commands.append(cmd)
        self.bearer_tokens.append(bearer_token)
        if self.error is not None:
            raise self.error
        return self.accepted_id or str(cmd.calculation_id)


class FakeMqReader:
    """Ersatz für :class:`ResultStreamReader` inklusive Readiness-Ping."""

    def __init__(
        self,
        record: CalculationRecord | None = None,
        error: Exception | None = None,
        *,
        ping_ok: bool = True,
    ) -> None:
        """Speichert Ergebnis, Fehler und Ping-Status."""
        self.record = record
        self.error = error
        self.ping_ok = ping_ok
        self.calls: list[tuple[UUID, int]] = []
        self.ping_count = 0

    async def await_result(
        self,
        calculation_id: UUID,
        timeout_ms: int = 5000,
    ) -> CalculationRecord:
        """Zeichnet Abruf auf und liefert Ergebnis oder Fehler."""
        self.calls.append((calculation_id, timeout_ms))
        if self.error is not None:
            raise self.error
        return self.record if self.record is not None else record(calculation_id)

    async def ping(self) -> bool:
        """Liefert den konfigurierten Redis-Status."""
        self.ping_count += 1
        return self.ping_ok


class FakeRecentReader:
    """Ersatz für :class:`RecentCalculationsReader`."""

    def __init__(
        self,
        records: list[CalculationRecord] | None = None,
        *,
        ping_ok: bool = True,
    ) -> None:
        """Speichert Historie und DB-Ping-Status."""
        self.records = records or []
        self.ping_ok = ping_ok
        self.history_calls: list[tuple[str, str]] = []
        self.by_id_calls: list[tuple[UUID | str, str, str]] = []
        self.ping_count = 0

    async def fetch_history(self, role: str, owner_sub: str) -> list[CalculationRecord]:
        """Zeichnet Rolle und Owner auf und liefert die vorbereitete Historie."""
        self.history_calls.append((role, owner_sub))
        return self.records

    async def fetch_by_id(
        self,
        calculation_id: UUID | str,
        role: str,
        owner_sub: str,
    ) -> CalculationRecord | None:
        """Zeichnet den Einzelabruf auf und liefert keinen Datensatz."""
        self.by_id_calls.append((calculation_id, role, owner_sub))
        return None

    async def ping(self) -> bool:
        """Liefert den konfigurierten DB-Status."""
        self.ping_count += 1
        return self.ping_ok


class FakeOtelGateway:
    """Ersatz für :class:`OtelGateway` mit aufgezeichneten Weiterleitungen."""

    def __init__(
        self,
        status: CollectorStatus | None = None,
        *,
        forward_status: int = 202,
        forward_body: bytes = b"",
        forward_content_encoding: str | None = None,
        forward_error: Exception | None = None,
    ) -> None:
        """Speichert Collector-Status und Weiterleitungsverhalten."""
        self.status = status or CollectorStatus(
            healthy=True,
            accepted_spans=0,
            failed_spans=0,
        )
        self.forward_status = forward_status
        self.forward_body = forward_body
        self.forward_content_encoding = forward_content_encoding
        self.forward_error = forward_error
        self.forward_calls: list[tuple[bytes, str]] = []
        self.forward_signals: list[tuple[str, bytes, str]] = []
        self.bearer_tokens: list[str] = []
        self.status_calls = 0

    async def forward_signal(
        self,
        signal: str,
        body: bytes,
        content_type: str,
        bearer_token: str,
    ) -> OtlpForwardResult:
        """Zeichnet Signal, Payload, Content-Type und Bearer-Token auf."""
        self.forward_signals.append((signal, body, content_type))
        self.bearer_tokens.append(bearer_token)
        if signal == "traces":
            self.forward_calls.append((body, content_type))
        if self.forward_error is not None:
            raise self.forward_error
        return OtlpForwardResult(
            status_code=self.forward_status,
            body=self.forward_body,
            content_encoding=self.forward_content_encoding,
        )

    async def check_collector_status(self) -> CollectorStatus:
        """Liefert den vorbereiteten Collector-Status."""
        self.status_calls += 1
        return self.status


class FakeUserRepository:
    """Ersatz für ``UserRepository`` mit aufgezeichneten Zugriffen."""

    def __init__(self, records: list[UserRecord] | None = None) -> None:
        """Indiziert die Nutzer nach ID."""
        self._by_id = {record.user_id: record for record in records or []}
        self.id_calls: list[int] = []
        self.created: list[tuple[str, str, str]] = []

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Zeichnet die ID auf und liefert den Nutzer oder ``None``."""
        self.id_calls.append(user_id)
        return self._by_id.get(user_id)

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Sucht den Nutzer nach Name (für die Protokoll-Konformität)."""
        return next(
            (record for record in self._by_id.values() if record.username == username),
            None,
        )

    async def create(
        self,
        username: str,
        password_hash: str,
        role: str,
    ) -> UserRecord | None:
        """Legt neue Nutzer an und liefert bei Namenskonflikt ``None``."""
        self.created.append((username, password_hash, role))
        if any(record.username == username for record in self._by_id.values()):
            return None
        record = UserRecord(
            user_id=max(self._by_id, default=0) + 1,
            username=username,
            role=role,
            password_hash=password_hash,
            disabled=False,
        )
        self._by_id[record.user_id] = record
        return record


class FakeSessionStore:
    """Ersatz für ``SessionStore`` für die Session-Abhängigkeit."""

    def __init__(self, identity: SessionIdentity | None = None) -> None:
        """Speichert die Identität, die ``get`` zurückliefert."""
        self.identity = identity
        self.get_calls: list[str] = []

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Zeichnet den Cookie-Wert auf und liefert die vorbereitete Identität."""
        self.get_calls.append(raw_id)
        return self.identity

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Liefert feste Cookie-Werte (in diesen Tests nicht benötigt)."""
        del user_id, role
        return "raw-session", "csrf-value"

    async def delete(self, raw_id: str) -> None:
        """Löscht nichts (in diesen Tests nicht benötigt)."""
        del raw_id

    async def purge_expired(self) -> None:
        """Bereinigt nichts; der Fake hält keine ablaufenden Einträge."""

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Vergleicht den CSRF-Header mit dem Wert der Session."""
        expected = session.csrf_secret
        return header_value is not None and hmac.compare_digest(header_value, expected)


@cache
def default_user() -> UserRecord:
    """Liefert den Standardnutzer für nicht explizit gesetzte Fakes."""
    return UserRecord(
        user_id=DEFAULT_USER_ID,
        username="ada",
        role="admin",
        password_hash="",
        disabled=False,
    )


@cache
def default_identity() -> SessionIdentity:
    """Liefert die Standard-Session für nicht explizit gesetzte Fakes."""
    return SessionIdentity(
        user_id=DEFAULT_USER_ID,
        username="ada",
        role="admin",
        csrf_secret=CSRF_TOKEN,
    )


def frontend_settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und echte Verbindungen."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        mq_timeout_ms=TEST_TIMEOUT_MS,
    )


def make_app(
    *,
    grpc_client: FakeGrpcClient | BackendGrpcClientProtocol | None = None,
    mq: FakeMqReader | None = None,
    recent: FakeRecentReader | None = None,
    otel: FakeOtelGateway | None = None,
    user_repository: FakeUserRepository | None = None,
    session_store: FakeSessionStore | None = None,
    token_issuer: TokenIssuer | None = None,
    otlp_rate_limiter: FakeRateLimiter | None = None,
) -> FastAPI:
    """Baut eine App mit ausschließlich injizierten Fakes."""
    extra: dict[str, Any] = {}
    if otlp_rate_limiter is not None:
        extra["otlp_rate_limiter"] = otlp_rate_limiter
    return create_frontend_app(
        settings=frontend_settings(),
        grpc_client=grpc_client if grpc_client is not None else FakeGrpcClient(),
        mq_reader=mq if mq is not None else FakeMqReader(),
        recent_reader=recent if recent is not None else FakeRecentReader(),
        otel_gateway=otel if otel is not None else FakeOtelGateway(),
        user_repository=(
            user_repository if user_repository is not None else FakeUserRepository([default_user()])
        ),
        session_store=(
            session_store if session_store is not None else FakeSessionStore(default_identity())
        ),
        token_issuer=token_issuer if token_issuer is not None else issuer(),
        **extra,
    )


def client(app: FastAPI, *, authenticated: bool = True) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client, der standardmäßig Session und CSRF-Token sendet."""
    transport = httpx.ASGITransport(app=app)
    cookies = {SESSION_COOKIE: "raw-session"} if authenticated else None
    headers = {"X-CSRF-Token": CSRF_TOKEN} if authenticated else None
    return httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies=cookies,
        headers=headers,
    )


def tracing_provider() -> tuple[TracerProvider, InMemorySpanExporter]:
    """Erzeugt einen Provider, der alle Spans sofort im Speicher sammelt."""
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider, exporter


def server_span_names(exporter: InMemorySpanExporter) -> list[str]:
    """Liefert die Namen aller beendeten SERVER-Spans."""
    return [span.name for span in exporter.get_finished_spans() if span.kind == SpanKind.SERVER]


def client_spans(exporter: InMemorySpanExporter) -> list[str]:
    """Liefert die Namen aller beendeten CLIENT-Spans."""
    return [span.name for span in exporter.get_finished_spans() if span.kind == SpanKind.CLIENT]
