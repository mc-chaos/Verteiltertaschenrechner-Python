#!/usr/bin/env python3
# Linting: ruff check tests/integration/test_distributed_flow_and_otel.py
# Testing: pytest tests/integration/test_distributed_flow_and_otel.py
# Frameworks: ruff, pytest, opentelemetry
"""Integrations-Tests für den verteilten Rechenfluss und die OTel-Korrelation.

Der Test koppelt die echte ``create_frontend_app`` über einen ASGI-``httpx``-
Transport mit der echten ``create_backend_app``. Die vier echten calcops-Apps
laufen ebenfalls in-process: Ein Routing-ASGI-Transport bindet sie über den
``HttpCalculationClient`` in den Backend-Worker ein. Dadurch laufen die echte
SOAP-1.1-Serialisierung, der WSDL-Endpunkt, der asynchrone Worker, der
HTTP-Dispatch, die In-Memory-Persistenz und der In-Memory-Redis-Stream
zusammen. Ein echter ``TracerProvider`` mit ``SimpleSpanProcessor`` und
``InMemorySpanExporter`` macht die durchgehende ``trace_id`` und den Span-Link
sichtbar.
"""

import asyncio
import hmac
from collections.abc import Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import cache
from typing import Any, Literal, cast
from uuid import UUID

import httpx
import pytest
from defusedxml import ElementTree as DefusedElementTree
from jwt.algorithms import RSAAlgorithm
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import AsyncOpenTelemetryTransport
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanContext, SpanKind

from services.backend.app import create_backend_app
from services.backend.calc_client import HttpCalculationClient
from services.backend.config import BackendSettings
from services.backend.mq_publisher import ResultStreamPublisher
from services.backend.token_exchange import TokenExchangeClient
from services.backend.worker import CalculationWorker
from services.calcops.app import create_calcops_app
from services.calcops.config import CalcopsSettings
from services.frontend.app import MintRateLimiter, create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import UserRecord
from services.frontend.config import FrontendSettings
from services.frontend.mq_reader import ResultStreamReader
from services.frontend.otel_gateway import CollectorStatus, OtlpForwardResult
from services.frontend.recent_records import RecentCalculationsReader
from services.frontend.soap_client import BackendSoapClient
from services.shared.bearer_auth import BearerTokenValidator, StaticKeyResolver
from services.shared.models import Operator, SubmitCalculationCommand
from services.shared.soap_protocol import CALC_NAMESPACE

MAX_OTEL_BYTES = 262_144
WSDL_NAMESPACE = "http://schemas.xmlsoap.org/wsdl/"
BACKEND_BASE_URL = "http://backend:8001"
SOAP_ENDPOINT = f"{BACKEND_BASE_URL}/ws/calculator"
CALC_ADD_HEALTH_URL = "http://calc-add:8002/healthz"
_SESSION_COOKIE = "calc_session"
_SESSION_RAW_ID = "raw-session"
_CSRF_TOKEN = "csrf-secret"
_TEST_USER_ID = 7
_TEST_USERNAME = "ada"
_EXCLUDE_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]
_CALC_SERVICE_NAMES: dict[Operator, str] = {
    "+": "calculator-add",
    "-": "calculator-sub",
    "*": "calculator-mul",
    "/": "calculator-div",
}


@cache
def _shared_token_issuer(issuer: str, ttl_seconds: int) -> TokenIssuer:
    """Liefert den Token-Aussteller je Konfiguration einmalig (RSA-Erzeugung ist teuer)."""
    return TokenIssuer(issuer=issuer, ttl_seconds=ttl_seconds)


class InMemoryCalculations:
    """Gemeinsame In-Memory-Datenbank für Backend-Repository und Historien-Reader."""

    def __init__(self) -> None:
        """Initialisiert die leere Tabelle mit einer monotonen UTC-Uhr."""
        self.rows: list[dict[str, object]] = []
        self._clock = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)

    def insert(self, command: SubmitCalculationCommand, result: Decimal) -> datetime:
        """Persistiert einen Datensatz und liefert den erzeugten Zeitstempel.

        Args:
            command: Validierter Berechnungsauftrag.
            result: Exakt berechnetes Ergebnis.

        Returns:
            Der monoton steigende UTC-Zeitstempel des neuen Datensatzes.
        """
        self._clock += timedelta(seconds=1)
        row: dict[str, object] = {
            "id": len(self.rows) + 1,
            "calculation_id": command.calculation_id,
            "operand_a": command.operand_a,
            "operator": command.operator,
            "operand_b": command.operand_b,
            "result": result,
            "created_at": self._clock,
        }
        self.rows.append(row)
        return self._clock

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Liefert die zehn neuesten Zeilen absteigend nach Zeitstempel und ID."""
        del query, args
        ordered = sorted(
            self.rows,
            key=lambda row: (cast(datetime, row["created_at"]), cast(int, row["id"])),
            reverse=True,
        )
        return ordered[:10]

    async def fetchval(self, query: str, *args: object) -> object:
        """Beantwortet den Readiness-Ping mit ``SELECT 1`` → ``1``."""
        del query, args
        return 1


class InMemoryRepository:
    """Repository-Ersatz mit optional erzwungenem Datenbankfehler."""

    def __init__(self, store: InMemoryCalculations, *, fail: bool = False) -> None:
        """Speichert Zielspeicher und Fehlermodus.

        Args:
            store: Gemeinsame In-Memory-Tabelle.
            fail: Ob ``insert_calculation`` einen Fehler auslösen soll.
        """
        self._store = store
        self._fail = fail

    async def insert_calculation(
        self,
        cmd: SubmitCalculationCommand,
        result: Decimal,
    ) -> datetime:
        """Persistiert den Datensatz oder löst den konfigurierten DB-Fehler aus."""
        if self._fail:
            raise RuntimeError("Datenbank nicht erreichbar")
        return self._store.insert(cmd, result)


class InMemoryUserRepository:
    """Nutzer-Repository-Ersatz mit genau einem aktiven Testnutzer."""

    def __init__(self, record: UserRecord) -> None:
        """Speichert den einzigen Nutzer.

        Args:
            record: Datensatz, den ``get_by_id`` und ``get_by_username`` liefern.
        """
        self._record = record
        self.id_calls: list[int] = []

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Testnutzer bei passender ID, sonst ``None``."""
        self.id_calls.append(user_id)
        return self._record if self._record.user_id == user_id else None

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert den Testnutzer bei passendem Namen, sonst ``None``."""
        return self._record if self._record.username == username else None


class InMemorySessionStore:
    """Session-Store-Ersatz, der genau eine feste Identität liefert."""

    def __init__(self, identity: SessionIdentity) -> None:
        """Speichert die Identität, die ``get`` zurückliefert.

        Args:
            identity: Gültige Session des Testnutzers.
        """
        self._identity = identity
        self.get_calls: list[str] = []

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Liefert feste Cookie-Werte; in diesen Tests wird nie eingeloggt."""
        del user_id, role
        return _SESSION_RAW_ID, _CSRF_TOKEN

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Zeichnet den Cookie-Wert auf und liefert die feste Identität."""
        self.get_calls.append(raw_id)
        return self._identity

    async def delete(self, raw_id: str) -> None:
        """Löscht nichts; Logout wird in diesen Tests nicht genutzt."""
        del raw_id

    async def purge_expired(self) -> None:
        """Bereinigt nichts; der Fake modelliert keine ablaufenden Einträge."""

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Vergleicht den CSRF-Header mit dem Secret der Session."""
        if not header_value:
            return False
        return hmac.compare_digest(header_value, session.csrf_secret)


class InMemoryStreamBroker:
    """Minimaler Redis-Streams-Ersatz mit blockierendem ``XREAD``-Verhalten."""

    def __init__(self) -> None:
        """Initialisiert leere Streams und Ereignisse je Stream-Key."""
        self.entries: dict[str, tuple[str, dict[str, str]]] = {}
        self.events: dict[str, Any] = {}
        self.expire_calls: list[tuple[str, int]] = []

    async def xadd(
        self,
        name: str,
        fields: dict[str, str],
        *,
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> str:
        """Schreibt genau einen Stream-Eintrag und weckt blockierende Leser."""
        del maxlen, approximate
        self.entries[name] = ("1-0", {str(key): str(value) for key, value in fields.items()})
        self.events.setdefault(name, asyncio.Event()).set()
        return "1-0"

    async def expire(self, name: str, time: int) -> bool:
        """Protokolliert die TTL eines Stream-Keys."""
        self.expire_calls.append((name, time))
        return True

    def pipeline(self, transaction: bool = True) -> "InMemoryStreamPipeline":
        """Erzeugt eine Pipeline, die Befehle erst bei ``execute`` ausführt."""
        del transaction
        return InMemoryStreamPipeline(self)

    async def xread(
        self,
        streams: dict[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> list[tuple[str, list[tuple[str, dict[str, str]]]]] | None:
        """Liest den angeforderten Key und blockiert bis zum Eintrag oder Timeout."""
        del count
        key = next(iter(streams))
        entry = self.entries.get(key)
        if entry is None:
            event = self.events.setdefault(key, asyncio.Event())
            timeout = None if block is None else block / 1000
            try:
                await asyncio.wait_for(event.wait(), timeout)
            except TimeoutError:
                return None
            entry = self.entries.get(key)
        if entry is None:
            return None
        return [(key, [entry])]

    async def ping(self) -> bool:
        """Meldet den Broker als erreichbar."""
        return True


class InMemoryStreamPipeline:
    """Sammelt Redis-Befehle und führt sie gebündelt in ``execute`` aus."""

    def __init__(self, broker: InMemoryStreamBroker) -> None:
        """Speichert den Broker für die spätere Ausführung.

        Args:
            broker: Gemeinsamer In-Memory-Stream-Broker.
        """
        self._broker = broker
        self._commands: list[tuple[str, tuple[object, ...]]] = []

    def xadd(
        self,
        name: str,
        fields: dict[str, str],
        *,
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> "InMemoryStreamPipeline":
        """Puffert einen ``XADD``-Befehl."""
        self._commands.append(("xadd", (name, fields, maxlen, approximate)))
        return self

    def expire(self, name: str, time: int) -> "InMemoryStreamPipeline":
        """Puffert einen ``EXPIRE``-Befehl."""
        self._commands.append(("expire", (name, time)))
        return self

    async def execute(self) -> list[object]:
        """Führt alle gepufferten Befehle in Reihenfolge aus."""
        results: list[object] = []
        for command, arguments in self._commands:
            if command == "xadd":
                name, fields, maxlen, approximate = cast(
                    tuple[str, dict[str, str], int | None, bool],
                    arguments,
                )
                results.append(
                    await self._broker.xadd(
                        name,
                        fields,
                        maxlen=maxlen,
                        approximate=approximate,
                    )
                )
            else:
                name, time = cast(tuple[str, int], arguments)
                results.append(await self._broker.expire(name, time))
        self._commands.clear()
        return results


class FakeOtelGateway:
    """OTel-Gateway-Ersatz, der Collector-Status und Weiterleitungen aufzeichnet."""

    def __init__(self) -> None:
        """Initialisiert einen gesunden Collector-Status."""
        self.forward_calls: list[tuple[bytes, str]] = []
        self.forward_signals: list[tuple[str, bytes, str]] = []
        self.bearer_tokens: list[str] = []
        self.status = CollectorStatus(
            healthy=True,
            accepted_spans=42,
            failed_spans=0,
            accepted_metric_points=21,
            accepted_log_records=11,
        )

    async def forward_signal(
        self,
        signal: str,
        body: bytes,
        content_type: str,
        bearer_token: str,
    ) -> OtlpForwardResult:
        """Zeichnet Signal, Payload und Bearer-Token auf und bestätigt ihn mit ``202``."""
        self.forward_signals.append((signal, body, content_type))
        self.bearer_tokens.append(bearer_token)
        if signal == "traces":
            self.forward_calls.append((body, content_type))
        return OtlpForwardResult(status_code=202)

    async def check_collector_status(self) -> CollectorStatus:
        """Liefert den vorbereiteten Collector-Status."""
        return self.status


class CalcopsRoutingTransport(httpx.AsyncBaseTransport):
    """Leitet Requests anhand des Ziel-Hosts an die passende calcops-ASGI-App weiter."""

    def __init__(self, apps: Mapping[str, Any]) -> None:
        """Erzeugt je Container-Host einen ASGI-Transport auf die zugehörige App.

        Args:
            apps: Zuordnung der Container-Hosts (``calc-add`` usw.) auf die Apps.
        """
        self._transports = {host: httpx.ASGITransport(app=app) for host, app in apps.items()}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Stellt den Request beim zuständigen calcops-Service zu."""
        transport = self._transports.get(request.url.host)
        if transport is None:
            raise httpx.ConnectError(
                f"Unbekannter calcops-Service: {request.url.host}",
                request=request,
            )
        return await transport.handle_async_request(request)


class UnreachableCalcopsTransport(httpx.AsyncBaseTransport):
    """Simuliert einen nicht erreichbaren calcops-Service durch Transportfehler."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """Bricht jeden Versuch mit einem Verbindungsfehler ab."""
        raise httpx.ConnectError("calcops-Service nicht erreichbar", request=request)


@dataclass
class Harness:
    """Gebündelte Testumgebung für einen isolierten Integrationslauf."""

    frontend: httpx.AsyncClient
    backend: httpx.AsyncClient
    calc_http: httpx.AsyncClient
    provider: TracerProvider
    exporter: InMemorySpanExporter
    store: InMemoryCalculations
    broker: InMemoryStreamBroker
    otel: FakeOtelGateway
    calc_apps: Mapping[str, Any]
    backend_app: Any
    _frontend_app: Any
    _soap_http: httpx.AsyncClient
    _exchange_http: httpx.AsyncClient

    async def drain(self) -> None:
        """Wartet alle Hintergrund-Tasks des Backend-Workers ab."""
        worker = cast(CalculationWorker, self.backend_app.state.worker)
        await worker.drain()

    async def aclose(self) -> None:
        """Schließt Clients, entfernt Instrumentierung und fährt den Provider herunter."""
        await self.frontend.aclose()
        await self.backend.aclose()
        await self._soap_http.aclose()
        await self._exchange_http.aclose()
        await self.calc_http.aclose()
        FastAPIInstrumentor.uninstrument_app(self._frontend_app)
        FastAPIInstrumentor.uninstrument_app(self.backend_app)
        for calc_app in self.calc_apps.values():
            FastAPIInstrumentor.uninstrument_app(calc_app)
        self.provider.shutdown()


class HarnessContext(AbstractAsyncContextManager[Harness]):
    """Async-Kontextmanager-Fabrik für :class:`Harness`."""

    def __init__(
        self,
        *,
        fail_repository: bool = False,
        calc_transport: httpx.AsyncBaseTransport | None = None,
        calc_max_attempts: int = 3,
    ) -> None:
        """Speichert Fehlermodus und die gewünschte calcops-Transportkonfiguration.

        Args:
            fail_repository: Ob das Repository einen Datenbankfehler auslösen soll.
            calc_transport: Optionaler Ersatz-Transport für die calcops-Services.
            calc_max_attempts: Maximale Versuchszahl des ``HttpCalculationClient``.
        """
        self._fail_repository = fail_repository
        self._calc_transport = calc_transport
        self._calc_max_attempts = calc_max_attempts
        self._harness: Harness | None = None

    async def __aenter__(self) -> Harness:
        """Baut Backend, calcops-Services, Frontend, Fakes und echte Tracer auf."""
        provider = TracerProvider()
        exporter = InMemorySpanExporter()
        provider.add_span_processor(SimpleSpanProcessor(exporter))

        store = InMemoryCalculations()
        broker = InMemoryStreamBroker()
        repository = InMemoryRepository(store, fail=self._fail_repository)
        publisher = ResultStreamPublisher(cast(Any, broker))
        backend_settings = BackendSettings()
        token_issuer = _shared_token_issuer(backend_settings.auth_issuer, 60)
        jwks_keys = cast(list[dict[str, Any]], token_issuer.jwks()["keys"])
        public_key = RSAAlgorithm.from_jwk(jwks_keys[0])
        token_validator = BearerTokenValidator(
            StaticKeyResolver({token_issuer.kid: public_key}),
            issuer=backend_settings.auth_issuer,
        )
        session_identity = SessionIdentity(
            user_id=_TEST_USER_ID,
            username=_TEST_USERNAME,
            role="user",
            csrf_secret=_CSRF_TOKEN,
        )
        session_store = InMemorySessionStore(session_identity)
        user_repository = InMemoryUserRepository(
            UserRecord(
                user_id=_TEST_USER_ID,
                username=_TEST_USERNAME,
                role="user",
                password_hash="",
                disabled=False,
            )
        )
        endpoints: dict[Operator, str] = {
            "+": backend_settings.calc_service_add_url,
            "-": backend_settings.calc_service_sub_url,
            "*": backend_settings.calc_service_mul_url,
            "/": backend_settings.calc_service_div_url,
        }
        calc_apps: dict[str, Any] = {
            httpx.URL(endpoints[operator]).host: create_calcops_app(
                settings=CalcopsSettings(operator=operator, service_name=service_name),
                tracer_provider=provider,
                token_validator=token_validator,
            )
            for operator, service_name in _CALC_SERVICE_NAMES.items()
        }
        calc_http = httpx.AsyncClient(
            transport=AsyncOpenTelemetryTransport(
                self._calc_transport or CalcopsRoutingTransport(calc_apps),
                tracer_provider=provider,
            ),
            timeout=httpx.Timeout(connect=0.4, read=0.8, write=0.8, pool=0.4),
        )
        calc_client = HttpCalculationClient(
            calc_http,
            endpoints,
            max_attempts=self._calc_max_attempts,
        )
        backend_app = create_backend_app(
            settings=backend_settings,
            repository=repository,
            publisher=publisher,
            token_validator=token_validator,
            tracer_provider=provider,
        )
        soap_transport = AsyncOpenTelemetryTransport(
            httpx.ASGITransport(app=backend_app),
            tracer_provider=provider,
        )
        soap_http = httpx.AsyncClient(
            transport=soap_transport,
            base_url=BACKEND_BASE_URL,
        )
        soap_client = BackendSoapClient(soap_http, SOAP_ENDPOINT)
        mq_reader = ResultStreamReader(
            cast(Any, broker),
            tracer=provider.get_tracer("calculator.frontend.mq"),
        )
        recent_reader = RecentCalculationsReader(cast(Any, store))
        otel = FakeOtelGateway()
        settings = FrontendSettings(
            enable_grpc_relay=False,
            enable_trace_export=False,
            enable_instrumentation=False,
            mq_timeout_ms=3000,
        )
        frontend_app = create_frontend_app(
            settings=settings,
            soap_client=soap_client,
            mq_reader=mq_reader,
            recent_reader=recent_reader,
            otel_gateway=otel,
            user_repository=user_repository,
            session_store=session_store,
            token_issuer=token_issuer,
            otlp_rate_limiter=MintRateLimiter(),
            tracer_provider=provider,
        )
        FastAPIInstrumentor.instrument_app(
            frontend_app,
            tracer_provider=provider,
            excluded_urls="/otel/.*,/healthz",
            exclude_spans=_EXCLUDE_SPANS,
        )

        exchange_http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=frontend_app),
            base_url="http://webui",
        )
        backend_app.state.worker = CalculationWorker(
            repository,
            publisher,
            backend_app.state.tracer,
            backend_app.state.worker_tasks,
            max_concurrency=backend_settings.worker_max_concurrency,
            max_pending=backend_settings.worker_max_pending,
            meter_provider=backend_app.state.meter_provider,
            logger=backend_app.state.logger,
            calc_client=calc_client,
            token_exchanger=TokenExchangeClient(
                "http://webui/auth/token-exchange",
                client=exchange_http,
            ),
        )

        frontend = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=frontend_app),
            base_url="http://webui",
            cookies={_SESSION_COOKIE: _SESSION_RAW_ID},
            headers={"X-CSRF-Token": _CSRF_TOKEN},
        )
        backend = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=backend_app),
            base_url=BACKEND_BASE_URL,
        )
        self._harness = Harness(
            frontend=frontend,
            backend=backend,
            calc_http=calc_http,
            provider=provider,
            exporter=exporter,
            store=store,
            broker=broker,
            otel=otel,
            calc_apps=calc_apps,
            backend_app=backend_app,
            _frontend_app=frontend_app,
            _soap_http=soap_http,
            _exchange_http=exchange_http,
        )
        return self._harness

    async def __aexit__(self, *exc_info: object) -> None:
        """Schließt die Testumgebung."""
        del exc_info
        if self._harness is not None:
            await self._harness.aclose()


def _harness(
    *,
    fail_repository: bool = False,
    calc_transport: httpx.AsyncBaseTransport | None = None,
    calc_max_attempts: int = 3,
) -> HarnessContext:
    """Erzeugt einen frischen, isolierten Integrations-Harness."""
    return HarnessContext(
        fail_repository=fail_repository,
        calc_transport=calc_transport,
        calc_max_attempts=calc_max_attempts,
    )


async def _calculate(
    harness: Harness,
    operand_a: str,
    operator: str,
    operand_b: str,
) -> httpx.Response:
    """Sendet eine Berechnung über die echte Frontend-REST-API."""
    return await harness.frontend.post(
        "/api/calculate",
        json={"operand_a": operand_a, "operator": operator, "operand_b": operand_b},
    )


async def test_wsdl_endpoint_delivers_valid_wsdl_1_1() -> None:
    """``GET /ws/calculator.wsdl`` liefert eine gültige WSDL-1.1-Beschreibung."""
    async with _harness() as harness:
        response = await harness.backend.get("/ws/calculator.wsdl")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/xml")

    root = DefusedElementTree.fromstring(response.content)
    assert root.tag == f"{{{WSDL_NAMESPACE}}}definitions"
    assert root.attrib["targetNamespace"] == CALC_NAMESPACE

    service = root.find(f"{{{WSDL_NAMESPACE}}}service")
    assert service is not None
    assert service.attrib["name"] == "CalculatorSoapService"

    operations = root.findall(f".//{{{WSDL_NAMESPACE}}}operation")
    assert any(operation.attrib.get("name") == "SubmitCalculation" for operation in operations)

    binding = root.find(f"{{{WSDL_NAMESPACE}}}binding")
    assert binding is not None
    soap_binding = binding.find("{http://schemas.xmlsoap.org/wsdl/soap/}binding")
    assert soap_binding is not None
    assert soap_binding.attrib["style"] == "document"


async def test_all_operators_and_decimal_precision_end_to_end() -> None:
    """Alle vier Operatoren laufen über SOAP, Worker, DB und Redis bis zur API."""
    cases = [
        ("12.5", "*", "4", "50"),
        ("7", "-", "9", "-2"),
        ("0.1", "+", "0.2", "0.3"),
        ("9", "/", "3", "3"),
    ]
    async with _harness() as harness:
        bodies: list[dict[str, object]] = []
        for operand_a, operator, operand_b, expected in cases:
            response = await _calculate(harness, operand_a, operator, operand_b)
            assert response.status_code == 200, response.text
            body = cast(dict[str, object], response.json())
            bodies.append(body)
            assert body["operand_a"] == operand_a
            assert body["operator"] == operator
            assert body["operand_b"] == operand_b
            assert body["result"] == expected
            assert isinstance(body["created_at"], str)
            assert str(body["created_at"]).endswith("Z")

        await harness.drain()
        history = await harness.frontend.get("/api/history")

    assert history.status_code == 200
    items = cast(dict[str, list[dict[str, object]]], history.json())["items"]
    assert [item["result"] for item in items] == ["3", "0.3", "-2", "50"]
    assert bodies[-1]["created_at"] == items[0]["created_at"]
    assert len(harness.store.rows) == 4
    assert len(harness.broker.expire_calls) == 4
    assert all(seconds == 60 for _, seconds in harness.broker.expire_calls)
    assert {key for key, _ in harness.broker.expire_calls} == {
        f"calc:result:{row['calculation_id']}" for row in harness.store.rows
    }


async def test_division_by_zero_is_rejected_and_never_persisted() -> None:
    """``/ 0`` und ``/ -0.0`` liefern ``422`` und erzeugen keinen Datensatz."""
    async with _harness() as harness:
        zero_response = await _calculate(harness, "5", "/", "0")
        negative_zero_response = await _calculate(harness, "5", "/", "-0.0")
        history = await harness.frontend.get("/api/history")

    assert zero_response.status_code == 422
    assert negative_zero_response.status_code == 422
    assert harness.store.rows == []
    items = cast(dict[str, list[dict[str, object]]], history.json())["items"]
    assert items == []


async def test_database_failure_after_202_yields_error_stream_and_502() -> None:
    """Ein DB-Fehler nach ``202`` erzeugt einen Fehlerstream und HTTP ``502``."""
    async with _harness(fail_repository=True) as harness:
        response = await _calculate(harness, "7", "+", "8")
        await harness.drain()

    assert response.status_code == 502
    error_entries = [
        entry for entry in harness.broker.entries.values() if entry[1].get("status") == "error"
    ]
    assert len(error_entries) == 1
    assert error_entries[0][1]["detail"] == "Berechnung fehlgeschlagen"
    assert harness.store.rows == []


async def test_unreachable_calcops_service_yields_error_stream_and_502() -> None:
    """Ein nicht erreichbarer calcops-Service erzeugt einen Fehlerstream und HTTP ``502``."""
    async with _harness(
        calc_transport=UnreachableCalcopsTransport(),
        calc_max_attempts=1,
    ) as harness:
        response = await _calculate(harness, "7", "+", "8")
        await harness.drain()
        history = await harness.frontend.get("/api/history")

    assert response.status_code == 502
    error_entries = [
        entry for entry in harness.broker.entries.values() if entry[1].get("status") == "error"
    ]
    assert len(error_entries) == 1
    assert error_entries[0][1]["error_code"] == "INTERNAL_ERROR"
    assert error_entries[0][1]["detail"] == "Berechnung fehlgeschlagen"
    assert harness.store.rows == []
    items = cast(dict[str, list[dict[str, object]]], history.json())["items"]
    assert items == []


async def test_history_returns_latest_ten_in_descending_order() -> None:
    """Nach zwölf Berechnungen liefert die Historie exakt die neuesten zehn."""
    cases = [(str(index), "+", "1") for index in range(1, 13)]
    async with _harness() as harness:
        calculation_ids: list[str] = []
        for operand_a, operator, operand_b in cases:
            response = await _calculate(harness, operand_a, operator, operand_b)
            assert response.status_code == 200, response.text
            body = cast(dict[str, object], response.json())
            calculation_ids.append(str(body["calculation_id"]))

        history = await harness.frontend.get("/api/history")

    assert history.status_code == 200
    items = cast(dict[str, list[dict[str, object]]], history.json())["items"]
    assert len(items) == 10
    assert [str(item["calculation_id"]) for item in items] == list(reversed(calculation_ids[-10:]))
    timestamps = [datetime.fromisoformat(str(item["created_at"])) for item in items]
    assert timestamps == sorted(timestamps, reverse=True)


async def test_otel_gateway_rejects_oversized_payload_and_wrong_method() -> None:
    """Mehr als 256 KiB liefern ``413``; andere Methoden liefern ``405``."""
    async with _harness() as harness:
        oversized = await harness.frontend.post(
            "/otel/v1/traces",
            content=b"x" * (MAX_OTEL_BYTES + 1),
            headers={"content-type": "application/x-protobuf"},
        )
        wrong_method = await harness.frontend.get("/otel/v1/traces")

    assert oversized.status_code == 413
    assert wrong_method.status_code == 405
    assert harness.otel.forward_calls == []


async def test_otel_metrics_and_logs_routes_forward_and_health_reports_counters() -> None:
    """Metrik-/Log-Routen leiten weiter; Readiness meldet alle Zähler."""
    async with _harness() as harness:
        metrics_response = await harness.frontend.post(
            "/otel/v1/metrics",
            content=b'{"resourceMetrics":[]}',
            headers={"content-type": "application/json"},
        )
        logs_response = await harness.frontend.post(
            "/otel/v1/logs",
            content=b'{"resourceLogs":[]}',
            headers={"content-type": "application/json"},
        )
        health_response = await harness.frontend.get("/api/health")

    assert metrics_response.status_code == 202
    assert logs_response.status_code == 202
    assert harness.otel.forward_signals == [
        ("metrics", b'{"resourceMetrics":[]}', "application/json"),
        ("logs", b'{"resourceLogs":[]}', "application/json"),
    ]
    body = cast(dict[str, object], health_response.json())
    assert body["accepted_metric_points"] == 21
    assert body["accepted_log_records"] == 11


def _span_url(span: ReadableSpan) -> str:
    """Liest die HTTP-URL aus den Attributen eines Spans."""
    attributes = span.attributes or {}
    for key in ("http.url", "url.full"):
        value = attributes.get(key)
        if isinstance(value, str):
            return value
    return ""


def _context(span: ReadableSpan) -> SpanContext:
    """Liefert den nicht-optionalen ``SpanContext`` eines beendeten Spans."""
    assert span.context is not None
    return span.context


async def test_trace_id_and_span_link_are_continuous_across_services() -> None:
    """Frontend, SOAP, Backend-Dispatch, calcops-Compute und MQ-Consume teilen eine ``trace_id``."""
    async with _harness() as harness:
        response = await _calculate(harness, "6", "*", "7")
        assert response.status_code == 200, response.text
        body = cast(dict[str, object], response.json())
        await harness.drain()
        spans = list(harness.exporter.get_finished_spans() or ())

    frontend_server = next(
        span
        for span in spans
        if span.name == "POST /api/calculate" and span.kind is SpanKind.SERVER
    )
    soap_client = next(
        span
        for span in spans
        if span.kind is SpanKind.CLIENT and _span_url(span).endswith("/ws/calculator")
    )
    backend_server = next(
        span
        for span in spans
        if span.name == "POST /ws/calculator"
        and _span_url(span).endswith("/ws/calculator")
        and span.kind is not SpanKind.CLIENT
    )
    dispatch = next(span for span in spans if span.name == "calculator.dispatch")
    calc_client = next(
        span
        for span in spans
        if span.kind is SpanKind.CLIENT and _span_url(span).endswith("/compute")
    )
    calcops_server = next(
        span
        for span in spans
        if span.name == "POST /compute"
        and _span_url(span).endswith("/compute")
        and span.kind is not SpanKind.CLIENT
    )
    compute = next(span for span in spans if span.name == "calculator.compute")
    consume = next(span for span in spans if span.name == "frontend.result.consume")

    assert dispatch.attributes is not None
    assert dispatch.attributes["calculation.id"] == str(body["calculation_id"])
    assert dispatch.attributes["calculation.operator"] == "*"
    assert dispatch.attributes["calculation.service"] == "calc-mul"
    assert compute.attributes is not None
    assert compute.attributes["calculation.operator"] == "*"
    assert compute.attributes["calculation.service"] == "calc-mul"

    trace_ids = {
        _context(frontend_server).trace_id,
        _context(soap_client).trace_id,
        _context(backend_server).trace_id,
        _context(dispatch).trace_id,
        _context(calc_client).trace_id,
        _context(calcops_server).trace_id,
        _context(compute).trace_id,
        _context(consume).trace_id,
    }
    assert len(trace_ids) == 1
    trace_id = trace_ids.pop()

    consume_links = consume.links or ()
    assert consume_links
    assert any(link.context.trace_id == trace_id for link in consume_links)

    assert soap_client.parent is not None
    assert soap_client.parent.span_id == _context(frontend_server).span_id
    assert backend_server.parent is not None
    assert backend_server.parent.span_id == _context(soap_client).span_id
    assert dispatch.parent is not None
    assert dispatch.parent.span_id == _context(backend_server).span_id
    assert calc_client.parent is not None
    assert calc_client.parent.span_id == _context(dispatch).span_id
    assert calcops_server.parent is not None
    assert calcops_server.parent.span_id == _context(calc_client).span_id
    assert compute.parent is not None
    assert compute.parent.span_id == _context(calcops_server).span_id


async def test_span_graph_has_no_asgi_frame_clutter_and_healthz_is_untraced() -> None:
    """Der Span-Graph enthält keine ASGI-Mikrospans und ``/healthz`` erzeugt keinen Span."""
    async with _harness() as harness:
        response = await _calculate(harness, "6", "*", "7")
        assert response.status_code == 200, response.text
        await harness.drain()
        spans = list(harness.exporter.get_finished_spans() or ())

        compute = next(span for span in spans if span.name == "calculator.compute")
        assert compute.start_time is not None
        assert compute.end_time is not None
        assert compute.start_time <= compute.end_time
        assert not any(span.name.endswith(("http send", "http receive")) for span in spans), [
            span.name for span in spans
        ]

        harness.exporter.clear()
        frontend_health = await harness.frontend.get("/healthz")
        backend_health = await harness.backend.get("/healthz")
        async with httpx.AsyncClient(
            transport=CalcopsRoutingTransport(harness.calc_apps),
        ) as calc_health_http:
            calcops_health = await calc_health_http.get(CALC_ADD_HEALTH_URL)
        health_spans = list(harness.exporter.get_finished_spans() or ())

    assert frontend_health.status_code == 200
    assert backend_health.status_code == 200
    assert calcops_health.status_code == 200
    assert calcops_health.json() == {"status": "ok"}
    assert health_spans == []


async def test_records_uuid_shape_is_preserved_between_api_and_history() -> None:
    """Die ``calculation_id`` bleibt zwischen API-Antwort und Historie identisch."""
    async with _harness() as harness:
        response = await _calculate(harness, "2", "+", "3")
        body = cast(dict[str, object], response.json())
        history = await harness.frontend.get("/api/history")

    calculation_id = UUID(str(body["calculation_id"]))
    items = cast(dict[str, list[dict[str, object]]], history.json())["items"]
    assert len(items) == 1
    assert UUID(str(items[0]["calculation_id"])) == calculation_id


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
