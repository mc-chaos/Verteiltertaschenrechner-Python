#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_backend_app.py
# Testing: pytest tests/unit/test_backend_app.py
# Frameworks: ruff, pytest, grpcio, fastapi

"""Unit-Tests für Backend-Konfiguration, gRPC-Servicer, Health und Lifespan (TASK-58).

Geprüft werden BackendSettings.from_env (Defaults, Overrides, Fehlermeldungen),
der Servicer-Vertrag (Validierung, Auth, Überlast mit RetryInfo, unerwartete
Fehler), /healthz (nur DB und MQ) sowie der gRPC-Lifespan mit injizierten
Ressourcen. Alle externen Abhängigkeiten laufen über benannte Fake-Klassen.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Final, cast
from uuid import UUID

import grpc
import httpx
import pytest
from fastapi import FastAPI
from google.rpc import error_details_pb2, status_pb2  # pyright: ignore[reportMissingTypeStubs]
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider

from services.backend.app import (
    CalculatorServicer,
    SubmitCalculationRequestMessage,
    SubmitCalculationResponseMessage,
    create_backend_app,
)
from services.backend.auth import InvalidTokenError, PermissionDeniedError, TokenIdentity
from services.backend.config import BackendSettings
from services.backend.worker import WorkerOverloadedError
from services.shared.decimal_math import Operator
from services.shared.models import CalculationRecord, SubmitCalculationCommand
from services.shared.proto import calculator_pb2

UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
CREATED_AT: Final[datetime] = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
RETRY_INFO_TYP: Final[str] = "type.googleapis.com/google.rpc.RetryInfo"
DEFAULT_ENDPUNKTE: Final[dict[str, str]] = {
    "+": "http://calc-add:8002/compute",
    "-": "http://calc-sub:8002/compute",
    "*": "http://calc-mul:8002/compute",
    "/": "http://calc-div:8002/compute",
}


class FakeServicerContext:
    """Benannte gRPC-Kontext-Attrappe: protokolliert Metadata, Codes und Abbrüche.

    ``abort`` zeichnet Code und Details auf und wirft ``grpc.aio.AbortError``,
    damit beide Fehlerpfade (set_code/set_details und abort) prüfbar bleiben.
    """

    def __init__(self, metadata: tuple[tuple[str, str], ...] = ()) -> None:
        """Initialisiert den Kontext mit den Invocation-Metadata."""
        self.metadata = metadata
        self.code: grpc.StatusCode | None = None
        self.details: str | None = None
        self.trailing_metadata: tuple[tuple[str, str | bytes], ...] | None = None
        self.abort_aufrufe: list[tuple[grpc.StatusCode, str]] = []

    def invocation_metadata(self) -> tuple[tuple[str, str], ...]:
        """Liefert die konfigurierten Invocation-Metadata."""
        return self.metadata

    def set_code(self, code: grpc.StatusCode) -> None:
        """Protokolliert den gRPC-Statuscode."""
        self.code = code

    def set_details(self, details: str) -> None:
        """Protokolliert die Fehlerdetails."""
        self.details = details

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str | bytes], ...]) -> None:
        """Protokolliert die Trailing-Metadata."""
        self.trailing_metadata = tuple(metadata)

    async def abort(self, code: grpc.StatusCode, details: str = "") -> None:
        """Protokolliert den Abbruch und wirft grpc.aio.AbortError."""
        self.code = code
        self.details = details
        self.abort_aufrufe.append((code, details))
        raise grpc.aio.AbortError


class RecordingWorker:
    """Benannte Worker-Attrappe: protokolliert schedule/drain und wirft optional."""

    def __init__(self, fehler: Exception | None = None) -> None:
        """Initialisiert die Attrappe mit optionalem schedule-Fehler."""
        self.fehler = fehler
        self.aufrufe: list[tuple[SubmitCalculationCommand, str, str]] = []
        self.drain_aufrufe = 0

    def schedule(self, command: SubmitCalculationCommand, owner_sub: str, owner_name: str) -> None:
        """Protokolliert den Auftrag und wirft einen konfigurierten Fehler."""
        self.aufrufe.append((command, owner_sub, owner_name))
        if self.fehler is not None:
            raise self.fehler

    async def drain(self) -> None:
        """Zählt den Drain-Aufruf."""
        self.drain_aufrufe += 1


class FakeAuthValidator:
    """Benannte Auth-Attrappe: liefert eine Identität oder wirft einen Auth-Fehler."""

    def __init__(
        self,
        identitaet: TokenIdentity | None = None,
        fehler: Exception | None = None,
    ) -> None:
        """Initialisiert die Attrappe mit Identität und optionalem Fehler."""
        self.identitaet = identitaet if identitaet is not None else TokenIdentity("u1", "Alice")
        self.fehler = fehler
        self.aufrufe: list[tuple[str | None, str]] = []

    async def validate(
        self, authorization: str | None, *, audience: str = "backend"
    ) -> TokenIdentity:
        """Protokolliert Header und Audience und liefert Identität oder Fehler."""
        self.aufrufe.append((authorization, audience))
        if self.fehler is not None:
            raise self.fehler
        return self.identitaet


class FakeHealthProbe:
    """Benannte Health-Attrappe: liefert bool oder Exception je abhängigem Dienst."""

    def __init__(self, db: bool | Exception = True, mq: bool | Exception = True) -> None:
        """Initialisiert die Attrappe mit den Zuständen von DB und MQ."""
        self.db = db
        self.mq = mq
        self.aufrufe: list[str] = []

    async def check_database(self) -> bool:
        """Protokolliert die DB-Prüfung und liefert Zustand oder Fehler."""
        self.aufrufe.append("db")
        if isinstance(self.db, Exception):
            raise self.db
        return self.db

    async def check_mq(self) -> bool:
        """Protokolliert die MQ-Prüfung und liefert Zustand oder Fehler."""
        self.aufrufe.append("mq")
        if isinstance(self.mq, Exception):
            raise self.mq
        return self.mq


class FakeCalculationClient:
    """Benannte Client-Attrappe für die App-Tests: protokolliert nur Aufrufe."""

    def __init__(self) -> None:
        """Initialisiert die Attrappe mit leerem Aufrufprotokoll."""
        self.aufrufe: list[tuple[Operator, str, str]] = []

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Protokolliert den Aufruf; die App-Tests dürfen keinen Dispatch auslösen."""
        self.aufrufe.append((operator, operand_a, operand_b))
        return "0"


class FakeRepository:
    """Benannte Repository-Attrappe für die App-Tests: liefert einen Zeitstempel."""

    def __init__(self) -> None:
        """Initialisiert die Attrappe mit leerem Aufrufprotokoll."""
        self.aufrufe: list[tuple[SubmitCalculationCommand, Decimal, str, str]] = []

    async def insert_calculation(
        self,
        command: SubmitCalculationCommand,
        result: Decimal,
        owner_sub: str,
        owner_name: str,
    ) -> datetime:
        """Protokolliert den Insert und liefert den festen Zeitstempel."""
        self.aufrufe.append((command, result, owner_sub, owner_name))
        return CREATED_AT


class FakePublisher:
    """Benannte Publisher-Attrappe für die App-Tests: protokolliert Publishes."""

    def __init__(self) -> None:
        """Initialisiert die Attrappe mit leeren Protokollen."""
        self.erfolge: list[tuple[CalculationRecord, str]] = []
        self.fehler_aufrufe: list[tuple[UUID, str, str]] = []

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Protokolliert den Erfolgs-Publish."""
        self.erfolge.append((record, traceparent))

    async def publish_error(self, calculation_id: UUID, detail: str, traceparent: str) -> None:
        """Protokolliert den Fehler-Publish."""
        self.fehler_aufrufe.append((calculation_id, detail, traceparent))


class FakeComputeHandler:
    """Benannter MockTransport-Handler: antwortet ohne Netzwerk mit einem Ergebnis."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Liefert eine 200-Antwort mit Ergebnis-String."""
        return httpx.Response(200, json={"result": "0"})


class RecordingAsyncClient(httpx.AsyncClient):
    """Benannter AsyncClient: zählt aclose-Aufrufe, damit injizierte Ressourcen prüfbar sind."""

    def __init__(self) -> None:
        """Initialisiert den Client mit MockTransport (kein Netzwerk)."""
        super().__init__(transport=httpx.MockTransport(FakeComputeHandler()))
        self.aclose_aufrufe = 0

    async def aclose(self) -> None:
        """Zählt das Schließen und schließt den Client."""
        self.aclose_aufrufe += 1
        await super().aclose()


class RecordingTracerProvider(TracerProvider):
    """Benannter TracerProvider: zählt shutdown-Aufrufe injizierter Ressourcen."""

    def __init__(self) -> None:
        """Initialisiert den Provider mit leerem Shutdown-Protokoll."""
        super().__init__()
        self.shutdown_aufrufe = 0

    def shutdown(self) -> None:
        """Zählt den Shutdown und fährt den Provider herunter."""
        self.shutdown_aufrufe += 1
        super().shutdown()


class RecordingMeterProvider(MeterProvider):
    """Benannter MeterProvider: zählt shutdown-Aufrufe injizierter Ressourcen."""

    def __init__(self, reader: InMemoryMetricReader) -> None:
        """Initialisiert den Provider mit In-Memory-Reader."""
        super().__init__(metric_readers=[reader])
        self.shutdown_aufrufe = 0

    def shutdown(self, timeout_millis: float = 30000) -> None:
        """Zählt den Shutdown und fährt den Provider herunter."""
        self.shutdown_aufrufe += 1
        super().shutdown(timeout_millis)


class FakeGrpcServer:
    """Benannte gRPC-Server-Attrappe: protokolliert Port, Start, Stop und Registrierung."""

    def __init__(self, port_ergebnis: int = 50051) -> None:
        """Initialisiert die Attrappe mit dem Rückgabewert von add_insecure_port."""
        self.port_ergebnis = port_ergebnis
        self.ports: list[str] = []
        self.gestartet = 0
        self.stop_argumente: list[float | None] = []
        self.handler_dienste: list[str] = []
        self.generic_handlers: list[object] = []

    def add_insecure_port(self, address: str) -> int:
        """Protokolliert die Adresse und liefert den konfigurierten Port."""
        self.ports.append(address)
        return self.port_ergebnis

    async def start(self) -> None:
        """Zählt den Start."""
        self.gestartet += 1

    async def stop(self, grace: float | None = None) -> None:
        """Protokolliert das Grace-Argument des Stopps."""
        self.stop_argumente.append(grace)

    def add_generic_rpc_handlers(self, handlers: tuple[object, ...]) -> None:
        """Protokolliert die generischen Handler."""
        self.generic_handlers.extend(handlers)

    def add_registered_method_handlers(self, service_name: str, handlers: object) -> None:
        """Protokolliert den registrierten Dienstnamen."""
        self.handler_dienste.append(service_name)

    # Der Parametername spiegelt die grpc.aio.Server-API (Keyword-Aufruf möglich).
    async def wait_for_termination(self, timeout: float | None = None) -> None:  # noqa: ASYNC109
        """Kehrt sofort zurück; die Attrappe hält keinen echten Server offen."""
        return None


class FakeGrpcServerFactory:
    """Benannte Factory: ersetzt grpc.aio.server und liefert die Server-Attrappe."""

    def __init__(self, server: FakeGrpcServer) -> None:
        """Initialisiert die Factory mit der Server-Attrappe."""
        self.server = server

    def __call__(self, *args: object, **kwargs: object) -> FakeGrpcServer:
        """Liefert die Server-Attrappe unabhängig von den Aufrufargumenten."""
        return self.server


def _baue_request(
    calculation_id: str = UUID_BEISPIEL,
    operand_a: str = "12.5",
    operator: str = "+",
    operand_b: str = "4",
) -> SubmitCalculationRequestMessage:
    """Baut die dynamische Proto-Request-Klasse mit den gegebenen Feldern."""
    # Die Klasse entsteht erst zur Laufzeit im Modul; pyright kennt sie statisch nicht.
    klasse = cast(
        "type[SubmitCalculationRequestMessage]",
        calculator_pb2.SubmitCalculationRequest,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    request = klasse()
    request.calculation_id = calculation_id
    request.operand_a = operand_a
    request.operator = operator
    request.operand_b = operand_b
    return request


async def _submit(
    servicer: CalculatorServicer,
    request: SubmitCalculationRequestMessage,
    context: FakeServicerContext,
) -> SubmitCalculationResponseMessage | None:
    """Ruft den Servicer auf; ein abort endet als None mit protokolliertem Code."""
    typisiert = cast(
        "grpc.aio.ServicerContext[SubmitCalculationRequestMessage, SubmitCalculationResponseMessage]",
        context,
    )
    try:
        return await servicer.SubmitCalculation(request, typisiert)
    except grpc.aio.AbortError:
        return None


def _baue_backend_app(
    probe: FakeHealthProbe,
) -> tuple[
    FastAPI,
    FakeCalculationClient,
    RecordingTracerProvider,
    RecordingMeterProvider,
    RecordingAsyncClient,
    RecordingWorker,
]:
    """Baut die App mit vollständig injizierten Fake-Abhängigkeiten."""
    calc_client = FakeCalculationClient()
    tracer_provider = RecordingTracerProvider()
    meter_provider = RecordingMeterProvider(InMemoryMetricReader())
    http_client = RecordingAsyncClient()
    worker = RecordingWorker()
    app = create_backend_app(
        settings=BackendSettings(grpc_port=50051),
        repository=FakeRepository(),
        publisher=FakePublisher(),
        calc_client=calc_client,
        auth_validator=FakeAuthValidator(),
        worker=worker,
        health_probe=probe,
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        http_client=http_client,
    )
    return app, calc_client, tracer_provider, meter_provider, http_client, worker


async def _raeume_auf(
    app: FastAPI,
    tracer_provider: TracerProvider,
    meter_provider: MeterProvider,
    http_client: httpx.AsyncClient,
) -> None:
    """Entfernt Instrumentierung, schließt den Test-Client und fährt Provider herunter."""
    FastAPIInstrumentor.uninstrument_app(app)
    HTTPXClientInstrumentor().uninstrument()
    await http_client.aclose()
    tracer_provider.shutdown()
    meter_provider.shutdown()


def test_from_env_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leere Umgebung: alle dokumentierten Standardwerte gelten."""
    monkeypatch.setattr(os, "environ", {})
    settings = BackendSettings.from_env()
    assert settings.service_name == "calculator-backend"
    assert settings.grpc_port == 50051
    assert settings.worker_max_concurrency == 16
    assert settings.worker_max_pending == 128
    assert settings.postgres_host == "db"
    assert settings.postgres_port == 5432
    assert settings.redis_host == "mq"
    assert settings.redis_port == 6379
    assert settings.otlp_endpoint is None
    assert settings.calc_dispatch.endpoints == DEFAULT_ENDPUNKTE
    assert settings.calc_dispatch.max_attempts == 3


def test_from_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Gesetzte Variablen überschreiben die Defaults vollständig."""
    monkeypatch.setattr(
        os,
        "environ",
        {
            "BACKEND_GRPC_PORT": "60000",
            "WORKER_MAX_CONCURRENCY": "4",
            "WORKER_MAX_PENDING": "8",
            "OTEL_SERVICE_NAME": "backend-test",
            "OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4317",
            "POSTGRES_HOST": "pg-test",
            "POSTGRES_PORT": "5433",
            "POSTGRES_USER": "calc",
            "POSTGRES_DB": "calcdb",
            "POSTGRES_MIN_POOL_SIZE": "2",
            "POSTGRES_MAX_POOL_SIZE": "20",
            "REDIS_HOST": "redis-test",
            "REDIS_PORT": "6380",
            "CALC_SERVICE_ADD_URL": "http://add-test:9000/compute",
            "CALC_CLIENT_MAX_ATTEMPTS": "2",
        },
    )
    settings = BackendSettings.from_env()
    assert settings.grpc_port == 60000
    assert settings.worker_max_concurrency == 4
    assert settings.worker_max_pending == 8
    assert settings.service_name == "backend-test"
    assert settings.otlp_endpoint == "http://collector:4317"
    assert settings.postgres_host == "pg-test"
    assert settings.postgres_port == 5433
    assert settings.postgres_user == "calc"
    assert settings.postgres_database == "calcdb"
    assert settings.postgres_min_pool_size == 2
    assert settings.postgres_max_pool_size == 20
    assert settings.redis_host == "redis-test"
    assert settings.redis_port == 6380
    assert settings.calc_dispatch.endpoints["+"] == "http://add-test:9000/compute"
    assert settings.calc_dispatch.endpoints["-"] == DEFAULT_ENDPUNKTE["-"]
    assert settings.calc_dispatch.max_attempts == 2


@pytest.mark.parametrize(
    ("variable", "wert"),
    [
        ("BACKEND_GRPC_PORT", "0"),
        ("BACKEND_GRPC_PORT", "65536"),
        ("BACKEND_GRPC_PORT", "abc"),
        ("WORKER_MAX_CONCURRENCY", "0"),
        ("WORKER_MAX_PENDING", "0"),
    ],
)
def test_from_env_ungueltige_werte(
    monkeypatch: pytest.MonkeyPatch, variable: str, wert: str
) -> None:
    """Ungültige Werte werfen ValueError mit deutscher Meldung samt Variablenname."""
    monkeypatch.setattr(os, "environ", {variable: wert})
    with pytest.raises(ValueError) as excinfo:
        BackendSettings.from_env()
    meldung = str(excinfo.value)
    assert variable in meldung
    assert "Ganzzahl" in meldung


async def test_servicer_erfolg_validiert_authentifiziert_und_plant_ein() -> None:
    """Erfolg: Auth mit audience=backend, validierter Auftrag beim Worker, accepted."""
    worker = RecordingWorker()
    validator = FakeAuthValidator(identitaet=TokenIdentity(subject="u1", name="Alice"))
    servicer = CalculatorServicer(worker=worker, auth_validator=validator)
    context = FakeServicerContext(metadata=(("authorization", "Bearer test"),))
    response = await _submit(servicer, _baue_request(), context)
    assert response is not None
    assert response.calculation_id == UUID_BEISPIEL
    assert response.status == "accepted"
    assert context.code is None
    assert validator.aufrufe == [("Bearer test", "backend")]
    # Bewusst untypisierte Übergabe: Das Modell validiert die Strings zur Laufzeit.
    erwarteter_command = SubmitCalculationCommand(
        **cast(
            "dict[str, Any]",
            {
                "calculation_id": UUID_BEISPIEL,
                "operand_a": "12.5",
                "operator": "+",
                "operand_b": "4",
            },
        )
    )
    assert worker.aufrufe == [(erwarteter_command, "u1", "Alice")]


@pytest.mark.parametrize(
    ("calculation_id", "operator", "operand_b", "detail_fragment"),
    [
        ("keine-uuid", "+", "4", None),
        (UUID_BEISPIEL, "%", "4", None),
        (UUID_BEISPIEL, "/", "0", "Division durch Null"),
    ],
    ids=["uuid", "operator", "division-durch-null"],
)
async def test_servicer_validierung_lehnt_ab(
    calculation_id: str, operator: str, operand_b: str, detail_fragment: str | None
) -> None:
    """Ungültige Aufträge: INVALID_ARGUMENT mit deutscher Meldung, kein schedule."""
    worker = RecordingWorker()
    servicer = CalculatorServicer(worker=worker, auth_validator=FakeAuthValidator())
    context = FakeServicerContext(metadata=(("authorization", "Bearer test"),))
    request = _baue_request(calculation_id=calculation_id, operator=operator, operand_b=operand_b)
    await _submit(servicer, request, context)
    assert context.code == grpc.StatusCode.INVALID_ARGUMENT
    assert context.details is not None
    assert context.details != ""
    if detail_fragment is not None:
        assert detail_fragment in context.details
    assert worker.aufrufe == []


@pytest.mark.parametrize(
    ("fehler", "code"),
    [
        (InvalidTokenError("Token fehlt oder ist ungültig."), grpc.StatusCode.UNAUTHENTICATED),
        (PermissionDeniedError("Rolle nicht erlaubt."), grpc.StatusCode.PERMISSION_DENIED),
    ],
    ids=["unauthentic", "permission-denied"],
)
async def test_servicer_auth_fehler(fehler: Exception, code: grpc.StatusCode) -> None:
    """Auth-Fehler werden auf UNAUTHENTICATED/PERMISSION_DENIED abgebildet."""
    worker = RecordingWorker()
    validator = FakeAuthValidator(fehler=fehler)
    servicer = CalculatorServicer(worker=worker, auth_validator=validator)
    context = FakeServicerContext(metadata=(("authorization", "Bearer test"),))
    await _submit(servicer, _baue_request(), context)
    assert context.code == code
    assert context.details is not None
    assert context.details != ""
    assert worker.aufrufe == []


async def test_servicer_ueberlast_liefert_unavailable_mit_retry_info() -> None:
    """Überlast: UNAVAILABLE mit grpc-status-details-bin und RetryInfo von 5 Sekunden."""
    worker = RecordingWorker(fehler=WorkerOverloadedError("Der Worker ist überlastet."))
    servicer = CalculatorServicer(worker=worker, auth_validator=FakeAuthValidator())
    context = FakeServicerContext(metadata=(("authorization", "Bearer test"),))
    await _submit(servicer, _baue_request(), context)
    assert context.code == grpc.StatusCode.UNAVAILABLE
    assert len(worker.aufrufe) == 1
    assert context.trailing_metadata is not None
    eintraege = {key.lower(): value for key, value in context.trailing_metadata}
    assert "grpc-status-details-bin" in eintraege
    roh = eintraege["grpc-status-details-bin"]
    assert isinstance(roh, bytes)
    status = status_pb2.Status()
    status.ParseFromString(roh)
    assert status.code == 14
    retry_details = [detail for detail in status.details if detail.type_url == RETRY_INFO_TYP]
    assert len(retry_details) == 1
    retry_info = error_details_pb2.RetryInfo()
    retry_info.ParseFromString(retry_details[0].value)
    assert retry_info.retry_delay.ToTimedelta() == timedelta(seconds=5)


async def test_servicer_unerwarteter_fehler_liefert_internal() -> None:
    """Ein unerwarteter Fehler wird INTERNAL mit deutscher Meldung."""
    worker = RecordingWorker(fehler=RuntimeError("Unerwarteter Fehler im Worker."))
    servicer = CalculatorServicer(worker=worker, auth_validator=FakeAuthValidator())
    context = FakeServicerContext(metadata=(("authorization", "Bearer test"),))
    await _submit(servicer, _baue_request(), context)
    assert context.code == grpc.StatusCode.INTERNAL
    assert context.details is not None
    assert context.details != ""


@pytest.mark.parametrize(
    ("db", "mq", "status", "body"),
    [
        (True, True, 200, {"status": "ok", "db": "ok", "mq": "ok"}),
        (False, True, 503, {"status": "degraded", "db": "down", "mq": "ok"}),
        (True, False, 503, {"status": "degraded", "db": "ok", "mq": "down"}),
        (
            RuntimeError("DB nicht erreichbar"),
            True,
            503,
            {"status": "degraded", "db": "down", "mq": "ok"},
        ),
        (
            True,
            ConnectionError("MQ nicht erreichbar"),
            503,
            {"status": "degraded", "db": "ok", "mq": "down"},
        ),
    ],
    ids=["beide-ok", "db-down", "mq-down", "db-exception", "mq-exception"],
)
async def test_healthz_prueft_nur_db_und_mq(
    db: bool | Exception, mq: bool | Exception, status: int, body: dict[str, str]
) -> None:
    """/healthz prüft nur Datenbank und MQ; Ausfälle liefern 503 mit degraded."""
    probe = FakeHealthProbe(db=db, mq=mq)
    app, calc_client, tracer_provider, meter_provider, http_client, _ = _baue_backend_app(probe)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            response = await client.get("/healthz")
        assert response.status_code == status
        antwort: object = response.json()
        assert antwort == body
        assert sorted(probe.aufrufe) == ["db", "mq"]
        assert calc_client.aufrufe == []
    finally:
        await _raeume_auf(app, tracer_provider, meter_provider, http_client)


async def test_lifespan_startet_und_beendet_grpc_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lifespan: Port 0.0.0.0:50051, Servicer registriert, Start vor yield, Stop(5) + drain."""
    server = FakeGrpcServer()
    monkeypatch.setattr(grpc.aio, "server", FakeGrpcServerFactory(server))
    app, _, tracer_provider, meter_provider, http_client, worker = _baue_backend_app(
        FakeHealthProbe()
    )
    try:
        async with app.router.lifespan_context(app):
            assert server.ports == ["0.0.0.0:50051"]
            assert server.handler_dienste == ["calculator.CalculatorService"]
            assert server.generic_handlers != []
            assert server.gestartet == 1
            assert server.stop_argumente == []
        assert server.stop_argumente == [5.0]
        assert worker.drain_aufrufe == 1
        assert http_client.aclose_aufrufe == 0
        assert not http_client.is_closed
        assert tracer_provider.shutdown_aufrufe == 0
        assert meter_provider.shutdown_aufrufe == 0
    finally:
        await _raeume_auf(app, tracer_provider, meter_provider, http_client)


async def test_lifespan_bricht_bei_port_null_ab(monkeypatch: pytest.MonkeyPatch) -> None:
    """Liefert add_insecure_port 0 zurück, bricht der Lifespan mit RuntimeError ab."""
    server = FakeGrpcServer(port_ergebnis=0)
    monkeypatch.setattr(grpc.aio, "server", FakeGrpcServerFactory(server))
    app, _, tracer_provider, meter_provider, http_client, _ = _baue_backend_app(FakeHealthProbe())
    try:
        with pytest.raises(RuntimeError):
            async with app.router.lifespan_context(app):
                pytest.fail("Der Lifespan hätte bei Port 0 abbrechen müssen.")
    finally:
        await _raeume_auf(app, tracer_provider, meter_provider, http_client)
