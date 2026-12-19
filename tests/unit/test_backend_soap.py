#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_backend_soap.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Unit-Tests für den SOAP-Backend-Service, den Async-Worker und die Datenbank.

Die Tests nutzen ASGI-``httpx``-Clients, Fake-Repositorys, Fake-Publisher und
einen injizierten Fake-Rechen-Client, damit weder PostgreSQL noch Redis noch
ein calcops-Service für die schnellen Unit-Tests benötigt werden.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from functools import cache
from typing import Any, ClassVar, cast
from uuid import UUID

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import httpx
import pytest
from defusedxml import ElementTree as DefusedElementTree
from jwt.algorithms import RSAAlgorithm
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

import services.backend.app as backend_app_module
from services.backend.app import create_backend_app
from services.backend.config import BackendSettings
from services.backend.mq_publisher import ResultStreamPublisher
from services.backend.repository import CalculationRepository
from services.backend.worker import CalculationWorker, WorkerOverloadedError
from services.frontend.auth.tokens import TokenIssuer
from services.shared.bearer_auth import (
    BearerTokenValidator,
    InsufficientScopeError,
    StaticKeyResolver,
    TokenIdentity,
)
from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.models import CalculationRecord, Operator, SubmitCalculationCommand
from services.shared.otel import OtelStdlibLoggingHandler
from services.shared.soap_protocol import (
    SOAP_ACTION_SUBMIT,
    build_submit_request_xml,
)
from tests.unit.support import metric_points as _metric_points

_CALCULATION_ID = UUID("550e8400-e29b-41d4-a716-446655440000")
_ISSUER = "http://frontend:8000"
_WSDL_NAMESPACE = "http://schemas.xmlsoap.org/wsdl/"


@cache
def _auth() -> tuple[TokenIssuer, BearerTokenValidator]:
    """Erzeugt einmalig einen Test-Aussteller und den passenden Validator."""
    issuer = TokenIssuer(issuer=_ISSUER, ttl_seconds=60)
    return issuer, _validator_for(issuer)


def _validator_for(issuer: TokenIssuer) -> BearerTokenValidator:
    """Baut einen Validator, der nur den Schlüssel dieses Ausstellers kennt."""
    keys = cast(list[dict[str, Any]], issuer.jwks()["keys"])
    public_key = RSAAlgorithm.from_jwk(keys[0])
    resolver = StaticKeyResolver({issuer.kid: public_key})
    return BearerTokenValidator(resolver, issuer=_ISSUER)


def _token(
    *,
    subject: str = "7",
    name: str = "ada",
    role: str = "user",
    audience: str = "backend",
    scope: str | None = None,
) -> str:
    """Stellt ein gültiges Test-Token aus."""
    issuer, _ = _auth()
    return issuer.issue(
        subject=subject,
        name=name,
        role=role,
        audience=audience,
        scope=scope,
    )


def _client(app: Any, *, authenticated: bool = True, token: str | None = None) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client, der standardmäßig ein gültiges Token sendet."""
    headers = {"Authorization": f"Bearer {token or _token()}"} if authenticated else {}
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        headers=headers,
    )


class _RaisingValidator:
    """Validator-Ersatz, der einen festen Fehler auslöst und Aufrufe protokolliert."""

    def __init__(self, error: Exception) -> None:
        """Speichert den Fehler, den ``validate`` auslösen soll."""
        self.error = error
        self.calls: list[tuple[str | None, str, str | None]] = []

    async def validate(
        self,
        authorization: str | None,
        *,
        audience: str,
        required_scope: str | None = None,
    ) -> TokenIdentity:
        """Protokolliert die Argumente und löst den konfigurierten Fehler aus."""
        self.calls.append((authorization, audience, required_scope))
        raise self.error


class FakeRepository:
    """In-Memory-Ersatz für ``CalculationRepository`` mit Aufrufprotokoll."""

    def __init__(self, events: list[str], *, fail: bool = False) -> None:
        """Initialisiert das Fake-Repository.

        Args:
            events: Gemeinsames Protokoll zur Prüfung der Schreibreihenfolge.
            fail: Ob ``insert_calculation`` eine Exception auslösen soll.
        """
        self.events = events
        self.fail = fail
        self.calls: list[tuple[SubmitCalculationCommand, Decimal]] = []
        self.created_at = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)

    async def insert_calculation(
        self,
        cmd: SubmitCalculationCommand,
        result: Decimal,
    ) -> datetime:
        """Protokolliert den DB-Write und liefert einen festen Zeitstempel."""
        self.events.append("insert")
        self.calls.append((cmd, result))
        if self.fail:
            raise RuntimeError("Datenbank nicht erreichbar")
        return self.created_at


class FakePublisher:
    """In-Memory-Ersatz für ``ResultStreamPublisher`` mit Aufrufprotokoll."""

    def __init__(self, events: list[str]) -> None:
        """Initialisiert den Fake-Publisher.

        Args:
            events: Gemeinsames Protokoll zur Prüfung der Schreibreihenfolge.
        """
        self.events = events
        self.success: list[tuple[CalculationRecord, str]] = []
        self.errors: list[tuple[UUID, str, str]] = []
        self.success_event = asyncio.Event()
        self.error_event = asyncio.Event()

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Protokolliert die Erfolgsmeldung im Stream."""
        self.events.append("publish_success")
        self.success.append((record, traceparent))
        self.success_event.set()

    async def publish_error(
        self,
        calculation_id: UUID,
        detail: str,
        traceparent: str,
    ) -> None:
        """Protokolliert die Fehlermeldung im Stream."""
        self.events.append("publish_error")
        self.errors.append((calculation_id, detail, traceparent))
        self.error_event.set()


class FakeCalculationClient:
    """In-Memory-Ersatz für den calcops-Client mit Aufrufprotokoll."""

    def __init__(self, events: list[str], *, result: str = "50", fail: bool = False) -> None:
        """Initialisiert den Fake-Client.

        Args:
            events: Gemeinsames Protokoll zur Prüfung der Ausführungsreihenfolge.
            result: Festkomma-String, den der Service angeblich zurückliefert.
            fail: Ob ``compute`` eine Exception auslösen soll.
        """
        self.events = events
        self.result = result
        self.fail = fail
        self.calls: list[tuple[Operator, str, str]] = []

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Protokolliert den Dispatch und liefert den konfigurierten Ergebnis-String."""
        self.events.append("compute")
        self.calls.append((operator, operand_a, operand_b))
        if self.fail:
            raise RuntimeError("calcops-Service nicht erreichbar")
        return self.result


def _make_app(
    repository: FakeRepository,
    publisher: FakePublisher,
    settings: BackendSettings | None = None,
    *,
    token_validator: Any = None,
) -> Any:
    """Erzeugt die Backend-App mit Fakes und einem isolierten TracerProvider."""
    _, validator = _auth()
    return create_backend_app(
        settings=settings or BackendSettings(),
        repository=repository,
        publisher=publisher,
        token_validator=token_validator if token_validator is not None else validator,
        tracer_provider=TracerProvider(),
    )


def _install_calc_client(app: Any, calc_client: FakeCalculationClient) -> None:
    """Ersetzt den App-Worker durch eine Instanz mit injiziertem Rechen-Client."""
    settings = app.state.settings
    app.state.worker = CalculationWorker.from_settings(
        settings,
        app.state.repository,
        app.state.publisher,
        app.state.tracer,
        app.state.worker_tasks,
        meter_provider=app.state.meter_provider,
        logger=app.state.logger,
        calc_client=calc_client,
    )


class BlockingRepository(FakeRepository):
    """Fake-Repository, das DB-Schreibvorgänge blockiert und Parallelität misst."""

    def __init__(self) -> None:
        """Initialisiert Zähler und Freigabe-Ereignisse."""
        super().__init__([])
        self.active = 0
        self.max_active = 0
        self.release = asyncio.Event()
        self.reached_limit = asyncio.Event()

    async def insert_calculation(
        self,
        cmd: SubmitCalculationCommand,
        result: Decimal,
    ) -> datetime:
        """Blockiert bis zur Freigabe und protokolliert die maximale Parallelität."""
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        self.calls.append((cmd, result))
        if self.active >= 2:
            self.reached_limit.set()
        try:
            await self.release.wait()
        finally:
            self.active -= 1
        return self.created_at


async def _await_event(event: asyncio.Event, delay: float = 2.0) -> None:
    """Wartet mit Timeout auf ein gesetztes Ereignis."""
    await asyncio.wait_for(event.wait(), delay)


def _raw_submit_request(operator: str, operand_b: str) -> bytes:
    """Baut einen rohen SOAP-Request für fachlich ungültige Eingaben."""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"
                  xmlns:calc="urn:verteilter-taschenrechner:soap:v1">
  <soapenv:Body>
    <calc:SubmitCalculationRequest>
      <calc:calculation_id>{_CALCULATION_ID}</calc:calculation_id>
      <calc:operand_a>5</calc:operand_a>
      <calc:operator>{operator}</calc:operator>
      <calc:operand_b>{operand_b}</calc:operand_b>
    </calc:SubmitCalculationRequest>
  </soapenv:Body>
</soapenv:Envelope>""".encode()


async def test_healthz_reports_ok() -> None:
    """``GET /healthz`` liefert den Liveness-Status als JSON."""
    app = _make_app(FakeRepository([]), FakePublisher([]))
    async with _client(app) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_wsdl_endpoint_serves_submit_calculation_definition() -> None:
    """``GET /ws/calculator.wsdl`` liefert eine gültige WSDL-1.1-Beschreibung."""
    app = _make_app(FakeRepository([]), FakePublisher([]))
    async with _client(app) as client:
        response = await client.get("/ws/calculator.wsdl")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/xml")
    assert "SubmitCalculation" in response.text
    assert "CalculatorSoapService" in response.text
    assert "urn:verteilter-taschenrechner:soap:v1" in response.text


async def test_wsdl_endpoint_declares_submit_fault_and_fault_message() -> None:
    """Die WSDL deklariert für SubmitCalculation einen Fault samt Fault-Message."""
    app = _make_app(FakeRepository([]), FakePublisher([]))
    async with _client(app) as client:
        response = await client.get("/ws/calculator.wsdl")

    assert response.status_code == 200
    root = DefusedElementTree.fromstring(response.content)

    port_type = root.find(f"{{{_WSDL_NAMESPACE}}}portType")
    assert port_type is not None, "WSDL enthält keinen wsdl:portType"
    operations = [
        operation
        for operation in port_type.findall(f"{{{_WSDL_NAMESPACE}}}operation")
        if operation.get("name") == "SubmitCalculation"
    ]
    assert len(operations) == 1, "SubmitCalculation fehlt im portType"
    faults = operations[0].findall(f"{{{_WSDL_NAMESPACE}}}fault")
    assert faults, "SubmitCalculation deklariert keinen wsdl:fault"
    fault = faults[0]
    assert fault.get("name"), "wsdl:fault hat keinen Namen"

    message_ref = fault.get("message")
    assert message_ref, "wsdl:fault verweist auf keine Message"
    message_name = message_ref.rsplit(":", 1)[-1]
    messages = {
        message.get("name"): message for message in root.findall(f"{{{_WSDL_NAMESPACE}}}message")
    }
    assert message_name in messages, f"Fault-Message {message_ref} fehlt in der WSDL"
    parts = messages[message_name].findall(f"{{{_WSDL_NAMESPACE}}}part")
    assert parts, f"Fault-Message {message_ref} enthält kein wsdl:part"


async def test_submit_accepts_and_persists_before_publishing() -> None:
    """Gültiger SOAP-Request liefert 202, dispatcht, schreibt in die DB und dann in MQ."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    calc_client = FakeCalculationClient(events)
    _install_calc_client(app, calc_client)
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="12.5",
        operator="*",
        operand_b="4",
    )
    async with _client(app) as client:
        response = await client.post(
            "/ws/calculator",
            content=build_submit_request_xml(command),
            headers={
                "Content-Type": "text/xml; charset=utf-8",
                "SOAPAction": SOAP_ACTION_SUBMIT,
            },
        )

    assert response.status_code == 202
    assert response.headers["content-type"].startswith("text/xml")
    assert str(_CALCULATION_ID) in response.text

    await _await_event(publisher.success_event)
    assert events == ["compute", "insert", "publish_success"]
    assert calc_client.calls == [("*", "12.5", "4")]
    assert len(publisher.success) == 1
    record, _traceparent = publisher.success[0]
    assert record.result == "50"
    assert record.operand_a == "12.5"
    assert record.operand_b == "4"
    assert record.created_at == "2026-12-06T12:00:00Z"


async def test_division_by_zero_returns_soap_fault_without_side_effects() -> None:
    """Division durch Null liefert einen SOAP-Fault und ruft weder DB noch MQ auf."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    async with _client(app) as client:
        response = await client.post(
            "/ws/calculator",
            content=_raw_submit_request("/", "0"),
            headers={"Content-Type": "text/xml; charset=utf-8"},
        )

    assert response.status_code == 400
    assert response.headers["content-type"].startswith("text/xml")
    assert "Fault" in response.text
    assert "Null ist als Divisor nicht erlaubt." in response.text
    assert repository.calls == []
    assert publisher.success == []
    assert publisher.errors == []
    assert events == []


async def test_db_failure_after_202_publishes_error_stream() -> None:
    """Ein DB-Fehler nach 202 erzeugt eine Fehlermeldung ohne unbehandelte Task-Exception."""
    events: list[str] = []
    repository = FakeRepository(events, fail=True)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    _install_calc_client(app, FakeCalculationClient(events))
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="7",
        operator="+",
        operand_b="8",
    )

    handled: list[dict[str, Any]] = []
    loop = asyncio.get_running_loop()
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: handled.append(context))
    try:
        async with _client(app) as client:
            response = await client.post(
                "/ws/calculator",
                content=build_submit_request_xml(command),
                headers={"Content-Type": "text/xml; charset=utf-8"},
            )

        assert response.status_code == 202
        await _await_event(publisher.error_event)
        await asyncio.sleep(0)
    finally:
        loop.set_exception_handler(previous_handler)

    assert publisher.success == []
    assert len(publisher.errors) == 1
    calculation_id, detail, _traceparent = publisher.errors[0]
    assert calculation_id == _CALCULATION_ID
    assert detail == "Berechnung fehlgeschlagen"
    assert events == ["compute", "insert", "publish_error"]
    assert handled == []
    assert not any(task for task in app.state.worker_tasks if not task.done())


async def test_calc_client_failure_publishes_error_without_persistence() -> None:
    """Ein Client-Fehler veröffentlicht INTERNAL_ERROR, ohne DB-Eintrag oder Erfolgs-Payload."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    calc_client = FakeCalculationClient(events, fail=True)
    _install_calc_client(app, calc_client)
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="7",
        operator="+",
        operand_b="8",
    )

    handled: list[dict[str, Any]] = []
    loop = asyncio.get_running_loop()
    previous_handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda _loop, context: handled.append(context))
    try:
        async with _client(app) as client:
            response = await client.post(
                "/ws/calculator",
                content=build_submit_request_xml(command),
                headers={"Content-Type": "text/xml; charset=utf-8"},
            )

        assert response.status_code == 202
        await _await_event(publisher.error_event)
        await app.state.worker.drain()
        await asyncio.sleep(0)
    finally:
        loop.set_exception_handler(previous_handler)

    assert calc_client.calls == [("+", "7", "8")]
    assert repository.calls == []
    assert publisher.success == []
    assert len(publisher.errors) == 1
    calculation_id, detail, _traceparent = publisher.errors[0]
    assert calculation_id == _CALCULATION_ID
    assert detail == "Berechnung fehlgeschlagen"
    assert events == ["compute", "publish_error"]
    assert handled == []


class StubRedisPipeline:
    """Minimale Redis-Pipeline, die Befehle puffert und ``execute`` zählt."""

    def __init__(self, client: "StubRedisClient") -> None:
        """Speichert den besitzenden Stub-Client für das Aufrufprotokoll.

        Args:
            client: Client, dessen Protokolllisten mitgeschrieben werden.
        """
        self._client = client

    def xadd(
        self,
        name: str,
        fields: dict[str, str],
        *,
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> "StubRedisPipeline":
        """Puffert ``XADD`` im Client-Protokoll und liefert die Pipeline zurück."""
        self._client.xadd_calls.append(
            {
                "name": name,
                "fields": dict(fields),
                "maxlen": maxlen,
                "approximate": approximate,
            }
        )
        return self

    def expire(self, name: str, time: int) -> "StubRedisPipeline":
        """Puffert ``EXPIRE`` im Client-Protokoll und liefert die Pipeline zurück."""
        self._client.expire_calls.append((name, time))
        return self

    async def execute(self) -> list[object]:
        """Zählt genau einen Pipeline-Round-Trip und liefert Beispielantworten."""
        self._client.execute_calls += 1
        return ["1-0", True]


class StubRedisClient:
    """Minimaler asynchroner Redis-Ersatz, der ``xadd``/``expire`` protokolliert."""

    def __init__(self) -> None:
        """Initialisiert leere Aufrufprotokolle."""
        self.xadd_calls: list[dict[str, Any]] = []
        self.expire_calls: list[tuple[str, int]] = []
        self.pipeline_calls: list[bool] = []
        self.execute_calls = 0

    def pipeline(self, transaction: bool = True) -> StubRedisPipeline:
        """Erzeugt eine Pipeline und protokolliert das ``transaction``-Flag."""
        self.pipeline_calls.append(transaction)
        return StubRedisPipeline(self)

    async def xadd(
        self,
        name: str,
        fields: dict[str, str],
        *,
        maxlen: int | None = None,
        approximate: bool = True,
    ) -> str:
        """Protokolliert einen Stream-Schreibvorgang und liefert eine Stream-ID."""
        self.xadd_calls.append(
            {
                "name": name,
                "fields": dict(fields),
                "maxlen": maxlen,
                "approximate": approximate,
            }
        )
        return "1-0"

    async def expire(self, name: str, time: int) -> bool:
        """Protokolliert das Setzen der Stream-TTL."""
        self.expire_calls.append((name, time))
        return True


class StubDatabasePool:
    """Minimaler asyncpg-Pool-Ersatz, der ``fetchval`` protokolliert."""

    def __init__(self, created_at: object) -> None:
        """Speichert den zurückzugebenden Zeitstempel.

        Args:
            created_at: Wert, den ``fetchval`` zurückliefert.
        """
        self.created_at = created_at
        self.fetchval_calls: list[tuple[str, tuple[object, ...]]] = []

    async def fetchval(self, query: str, *args: object) -> object:
        """Protokolliert SQL und Parameter und liefert den konfigurierten Wert."""
        self.fetchval_calls.append((query, args))
        return self.created_at


async def test_result_stream_publisher_writes_success_and_error_payloads() -> None:
    """Der echte Publisher schreibt korrekte XADD-Felder und exakt ``MAXLEN 1``."""
    stub = StubRedisClient()
    publisher = ResultStreamPublisher(cast(Any, stub))
    record = CalculationRecord(
        calculation_id=_CALCULATION_ID,
        operand_a="12.5",
        operator="*",
        operand_b="4",
        result="50",
        created_at="2026-12-06T12:00:00Z",
    )
    traceparent = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

    await publisher.publish_success(record, traceparent)
    await publisher.publish_error(_CALCULATION_ID, "Berechnung fehlgeschlagen", traceparent)

    assert len(stub.xadd_calls) == 2
    success_call, error_call = stub.xadd_calls
    expected_key = f"calc:result:{_CALCULATION_ID}"
    assert success_call["name"] == expected_key
    assert success_call["maxlen"] == 1
    assert success_call["approximate"] is False
    assert success_call["fields"] == {
        "status": "ok",
        "calculation_id": str(_CALCULATION_ID),
        "operand_a": "12.5",
        "operator": "*",
        "operand_b": "4",
        "result": "50",
        "created_at": "2026-12-06T12:00:00Z",
        "traceparent": traceparent,
    }
    assert error_call["name"] == expected_key
    assert error_call["maxlen"] == 1
    assert error_call["approximate"] is False
    assert error_call["fields"] == {
        "status": "error",
        "error_code": "INTERNAL_ERROR",
        "detail": "Berechnung fehlgeschlagen",
        "traceparent": traceparent,
    }
    assert stub.expire_calls == [(expected_key, 60), (expected_key, 60)]
    assert stub.pipeline_calls == [True, True]
    assert stub.execute_calls == 2


async def test_repository_inserts_and_returns_database_timestamp() -> None:
    """Das echte Repository nutzt ``RETURNING created_at`` und reicht Decimal-Parameter durch."""
    created_at = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    stub = StubDatabasePool(created_at)
    repository = CalculationRepository(cast(Any, stub))
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="12.5",
        operator="*",
        operand_b="4",
        owner_sub="7",
        owner_name="ada",
    )

    returned = await repository.insert_calculation(command, Decimal("50"))

    assert returned is created_at
    assert len(stub.fetchval_calls) == 1
    sql, parameters = stub.fetchval_calls[0]
    assert "INSERT INTO calculations" in sql
    assert "RETURNING created_at" in sql
    assert "owner_sub" in sql
    assert "owner_name" in sql
    assert len(parameters) == 7
    assert _CALCULATION_ID in parameters
    assert Decimal("12.5") in parameters
    assert "*" in parameters
    assert Decimal("4") in parameters
    assert Decimal("50") in parameters
    assert "7" in parameters
    assert "ada" in parameters


async def test_repository_rejects_unexpected_database_timestamp() -> None:
    """Ein unerwarteter Rückgabetyp aus ``fetchval`` führt zu einem ``RuntimeError``."""
    repository = CalculationRepository(cast(Any, StubDatabasePool("kein Zeitstempel")))
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="1",
        operator="+",
        operand_b="2",
    )

    with pytest.raises(RuntimeError, match="created_at"):
        await repository.insert_calculation(command, Decimal("3"))


async def test_oversized_soap_body_returns_fault() -> None:
    """Mehr als 64 KiB Request-Body werden mit einem SOAP-Fault abgewiesen."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    oversized_body = b"<soapenv:Envelope>" + b"A" * (64 * 1024)
    async with _client(app) as client:
        response = await client.post(
            "/ws/calculator",
            content=oversized_body,
            headers={"Content-Type": "text/xml; charset=utf-8"},
        )

    assert response.status_code == 413
    assert response.headers["content-type"].startswith("text/xml")
    assert "Fault" in response.text
    assert "Größenlimit" in response.text
    assert repository.calls == []
    assert publisher.success == []
    assert publisher.errors == []


async def test_oversized_streamed_soap_body_returns_fault() -> None:
    """Ohne Content-Length bricht das Streaming-Limit den Body hart ab."""
    app = _make_app(FakeRepository([]), FakePublisher([]))

    async def _chunks() -> AsyncIterator[bytes]:
        yield b"<soapenv:Envelope>"
        for _ in range(65):
            yield b"A" * 1024

    async with _client(app) as client:
        response = await client.post(
            "/ws/calculator",
            content=_chunks(),
            headers={"Content-Type": "text/xml; charset=utf-8"},
        )

    assert response.status_code == 413
    assert "Fault" in response.text
    assert "Größenlimit" in response.text


async def test_worker_limits_concurrent_database_writes() -> None:
    """Der Semaphore begrenzt gleichzeitige DB-Writes auf ``max_concurrency``."""
    repository = BlockingRepository()
    publisher = FakePublisher([])
    settings = BackendSettings(worker_max_concurrency=2, worker_max_pending=16)
    app = _make_app(repository, publisher, settings)
    _install_calc_client(app, FakeCalculationClient([]))
    commands = [
        SubmitCalculationCommand(
            calculation_id=UUID(int=index + 1),
            operand_a=str(index),
            operator="+",
            operand_b="1",
        )
        for index in range(5)
    ]
    async with _client(app) as client:
        for command in commands:
            response = await client.post(
                "/ws/calculator",
                content=build_submit_request_xml(command),
                headers={"Content-Type": "text/xml; charset=utf-8"},
            )
            assert response.status_code == 202

        await _await_event(repository.reached_limit)
        assert repository.max_active == 2

        repository.release.set()
        await app.state.worker.drain()

    assert repository.max_active == 2
    assert len(repository.calls) == len(commands)


async def test_worker_factory_applies_limits_from_settings() -> None:
    """Die Fabrik übernimmt die Grenzen aus den Settings und reicht Dienste durch."""
    repository = BlockingRepository()
    publisher = FakePublisher([])
    worker = CalculationWorker.from_settings(
        BackendSettings(worker_max_concurrency=1, worker_max_pending=1),
        repository,
        publisher,
        TracerProvider().get_tracer("worker-factory"),
        set(),
        calc_client=FakeCalculationClient([]),
    )
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="1",
        operator="+",
        operand_b="2",
    )

    worker.schedule(command)
    with pytest.raises(WorkerOverloadedError):
        worker.schedule(command)
    repository.release.set()
    await worker.drain()

    assert len(repository.calls) == 1
    assert len(publisher.success) == 1


async def test_submit_returns_server_fault_when_pending_queue_is_full() -> None:
    """Bei erreichter ``max_pending``-Grenze antwortet das Backend mit 503-Fault.

    Der Überlast-Pfad trägt zusätzlich ``Retry-After`` mit dem dokumentierten
    Wert von 5 Sekunden, damit das Frontend keine Wartezeit erfinden muss.
    """
    repository = BlockingRepository()
    publisher = FakePublisher([])
    settings = BackendSettings(worker_max_concurrency=1, worker_max_pending=1)
    app = _make_app(repository, publisher, settings)
    _install_calc_client(app, FakeCalculationClient([]))
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="1",
        operator="+",
        operand_b="2",
    )

    async with _client(app) as client:
        first = await client.post(
            "/ws/calculator",
            content=build_submit_request_xml(command),
            headers={"Content-Type": "text/xml; charset=utf-8"},
        )
        second = await client.post(
            "/ws/calculator",
            content=build_submit_request_xml(command),
            headers={"Content-Type": "text/xml; charset=utf-8"},
        )

        assert "soapenv:Server" in second.text
        assert "Fault" in second.text

        repository.release.set()
        await app.state.worker.drain()

    assert first.status_code == 202
    assert second.status_code == 503
    assert second.headers["content-type"].startswith("text/xml")
    assert second.headers["retry-after"] == "5"
    assert len(repository.calls) == 1
    assert len(publisher.success) == 1


class _NoopInstrumentor:
    """Ersetzt globale Treiber-Instrumentoren in isolierten Lifespan-Tests."""

    def instrument(self, *args: object, **kwargs: object) -> None:
        """Ignoriert die Instrumentierung vollständig."""
        del args, kwargs

    def uninstrument(self, *args: object, **kwargs: object) -> None:
        """Ignoriert das Entfernen der Instrumentierung vollständig."""
        del args, kwargs


class _ClosingPool:
    """Minimaler asyncpg-Pool, der nur das Schließen protokolliert."""

    def __init__(self) -> None:
        """Initialisiert den Pool im geöffneten Zustand."""
        self.closed = False

    async def close(self) -> None:
        """Markiert den Pool als geschlossen."""
        self.closed = True


class _FakeRedisClient:
    """Minimaler Redis-Client, der Instanzen und ``aclose`` protokolliert."""

    instances: ClassVar[list["_FakeRedisClient"]] = []

    def __init__(self, **kwargs: object) -> None:
        """Ignoriert Verbindungsparameter und registriert die Instanz.

        Args:
            **kwargs: Verbindungsparameter des echten Redis-Clients.
        """
        del kwargs
        self.closed = False
        _FakeRedisClient.instances.append(self)

    async def aclose(self) -> None:
        """Markiert den Client als geschlossen."""
        self.closed = True


async def test_backend_lifespan_passes_stateless_pool_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Der echte Lifespan übergibt den zustandslosen Reset-Callback an ``create_pool``."""
    captured: dict[str, object] = {}
    pool = _ClosingPool()

    async def fake_create_pool(**kwargs: object) -> _ClosingPool:
        """Zeichnet die Pool-Parameter auf und liefert einen schließbaren Pool."""
        captured.update(kwargs)
        return pool

    monkeypatch.setattr(backend_app_module, "AsyncPGInstrumentor", _NoopInstrumentor)
    monkeypatch.setattr(backend_app_module, "RedisInstrumentor", _NoopInstrumentor)

    app = create_backend_app(
        settings=BackendSettings(),
        token_validator=_auth()[1],
        tracer_provider=TracerProvider(),
    )
    monkeypatch.setattr(asyncpg, "create_pool", fake_create_pool)
    monkeypatch.setattr(backend_app_module, "Redis", _FakeRedisClient)
    async with app.router.lifespan_context(app):
        pass

    assert captured["reset"] is reset_stateless_pg_connection
    assert pool.closed is True
    assert len(_FakeRedisClient.instances) == 1
    assert _FakeRedisClient.instances[0].closed is True


class _RecordingTracerProvider(TracerProvider):
    """SDK-TracerProvider, der seine ``shutdown``-Aufrufe zählt."""

    def __init__(self) -> None:
        """Initialisiert den Provider mit leerem Zähler."""
        super().__init__()
        self.shutdown_calls = 0

    def shutdown(self) -> None:
        """Zählt den Aufruf und fährt den SDK-Provider herunter."""
        self.shutdown_calls += 1
        super().shutdown()


def _install_lifespan_fakes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ersetzt Instrumentoren, Redis und den asyncpg-Pool für den echten Lifespan."""
    monkeypatch.setattr(backend_app_module, "AsyncPGInstrumentor", _NoopInstrumentor)
    monkeypatch.setattr(backend_app_module, "RedisInstrumentor", _NoopInstrumentor)

    async def fake_create_pool(**kwargs: object) -> _ClosingPool:
        """Ignoriert die Pool-Parameter und liefert einen schließbaren Pool."""
        del kwargs
        return _ClosingPool()

    monkeypatch.setattr(asyncpg, "create_pool", fake_create_pool)
    monkeypatch.setattr(backend_app_module, "Redis", _FakeRedisClient)


async def test_backend_lifespan_shuts_down_self_created_tracer_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Der echte Lifespan fährt den selbst erzeugten TracerProvider herunter."""
    provider = _RecordingTracerProvider()

    def fake_configure_otel(**kwargs: object) -> _RecordingTracerProvider:
        """Liefert den aufzeichnenden Provider statt der echten OTel-Konfiguration."""
        del kwargs
        return provider

    monkeypatch.setattr(backend_app_module, "configure_otel", fake_configure_otel)
    _install_lifespan_fakes(monkeypatch)

    app = create_backend_app(settings=BackendSettings(), token_validator=_auth()[1])
    async with app.router.lifespan_context(app):
        pass

    assert provider.shutdown_calls == 1


async def test_backend_lifespan_keeps_injected_tracer_provider_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein injizierter TracerProvider gehört dem Aufrufer und bleibt offen."""
    provider = _RecordingTracerProvider()
    _install_lifespan_fakes(monkeypatch)

    app = create_backend_app(
        settings=BackendSettings(),
        token_validator=_auth()[1],
        tracer_provider=provider,
    )
    try:
        async with app.router.lifespan_context(app):
            pass
        shutdown_calls = provider.shutdown_calls
    finally:
        provider.shutdown()

    assert shutdown_calls == 0


@pytest.mark.parametrize("preload_ok", [True, False])
async def test_backend_lifespan_preloads_jwks_best_effort(
    monkeypatch: pytest.MonkeyPatch, preload_ok: bool
) -> None:
    """Der Lifespan lädt die JWKS vor; ein Fehler verhindert den Start nicht."""
    preloads: list[bool] = []

    class _RecordingResolver:
        """JWKS-Resolver-Ersatz, der den Preload protokolliert."""

        def __init__(self, jwks_url: str) -> None:
            """Speichert die konfigurierte JWKS-URL."""
            self.jwks_url = jwks_url

        async def preload(self) -> bool:
            """Protokolliert den Preload und meldet das konfigurierte Ergebnis."""
            preloads.append(preload_ok)
            return preload_ok

        async def resolve(self, kid: str | None) -> object | None:
            """Meldet jeden Schlüssel als unbekannt."""
            del kid
            return None

    monkeypatch.setattr(backend_app_module, "JwksKeyResolver", _RecordingResolver)
    _install_lifespan_fakes(monkeypatch)

    app = create_backend_app(settings=BackendSettings())
    async with app.router.lifespan_context(app):
        pass

    assert preloads == [preload_ok]


async def test_backend_records_metrics_and_trace_correlated_logs() -> None:
    """Backend emittiert Custom-Metriken und Logs mit aktiver Trace-ID."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    span_exporter = InMemorySpanExporter()
    tracer_provider = TracerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    log_exporter = InMemoryLogRecordExporter()
    logger_provider = LoggerProvider()
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))

    repository = FakeRepository([])
    publisher = FakePublisher([])
    app = create_backend_app(
        settings=BackendSettings(),
        repository=repository,
        publisher=publisher,
        token_validator=_auth()[1],
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        logger_provider=logger_provider,
    )
    _install_calc_client(app, FakeCalculationClient([]))
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="12.5",
        operator="*",
        operand_b="4",
    )
    try:
        async with _client(app) as client:
            response = await client.post(
                "/ws/calculator",
                content=build_submit_request_xml(command),
                headers={"Content-Type": "text/xml; charset=utf-8"},
            )
        await _await_event(publisher.success_event)
        await app.state.worker.drain()

        counter_points = _metric_points(reader, "calculator.backend.calculations")
        histogram_points = _metric_points(reader, "calculator.backend.compute.duration")
        records = [entry.log_record for entry in log_exporter.get_finished_logs()]
        finished_spans = span_exporter.get_finished_spans()
        dispatch_span = next(span for span in finished_spans if span.name == "calculator.dispatch")
    finally:
        tracer_provider.shutdown()
        meter_provider.shutdown()
        logger_provider.shutdown()

    assert response.status_code == 202
    assert any(
        point.attributes == {"operator": "*", "status": "ok"} and point.value == 1
        for point in counter_points
    )
    assert histogram_points
    assert histogram_points[0].attributes == {"operator": "*"}
    computation_logs = [record for record in records if "persistiert" in str(record.body)]
    assert computation_logs
    assert dispatch_span.context is not None
    assert computation_logs[0].trace_id == dispatch_span.context.trace_id
    assert dispatch_span.attributes is not None
    assert dispatch_span.attributes["calculation.id"] == str(_CALCULATION_ID)
    assert dispatch_span.attributes["calculation.operator"] == "*"
    assert dispatch_span.attributes["calculation.service"] == "calc-mul"
    assert not any(span.name == "calculator.compute" for span in finished_spans)


async def test_backend_records_rejected_metric_on_soap_fault() -> None:
    """Ein SOAP-Fault zählt als ``status=rejected`` mit erkanntem Operator."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    app = create_backend_app(
        settings=BackendSettings(),
        repository=FakeRepository([]),
        publisher=FakePublisher([]),
        token_validator=_auth()[1],
        tracer_provider=TracerProvider(),
        meter_provider=meter_provider,
        logger_provider=LoggerProvider(),
    )
    try:
        async with _client(app) as client:
            response = await client.post(
                "/ws/calculator",
                content=_raw_submit_request("/", "0"),
                headers={"Content-Type": "text/xml; charset=utf-8"},
            )
        counter_points = _metric_points(reader, "calculator.backend.calculations")
    finally:
        meter_provider.shutdown()

    assert response.status_code == 400
    assert any(
        point.attributes == {"operator": "/", "status": "rejected"} for point in counter_points
    )


def test_backend_log_handler_is_attached_only_once() -> None:
    """Mehrere App-Erzeugungen erzeugen keinen doppelten OTel-Log-Handler."""
    first_provider = LoggerProvider()
    second_provider = LoggerProvider()
    create_backend_app(
        settings=BackendSettings(),
        repository=FakeRepository([]),
        publisher=FakePublisher([]),
        tracer_provider=TracerProvider(),
        logger_provider=first_provider,
    )
    create_backend_app(
        settings=BackendSettings(),
        repository=FakeRepository([]),
        publisher=FakePublisher([]),
        tracer_provider=TracerProvider(),
        logger_provider=second_provider,
    )
    handlers = [
        handler
        for handler in logging.getLogger("calculator.backend").handlers
        if isinstance(handler, OtelStdlibLoggingHandler)
    ]
    assert len(handlers) == 1


async def test_repository_prepends_sqlcommenter_inside_active_span() -> None:
    """Ein aktiver Span erzeugt den SQLCommenter-traceparent-Kommentar."""
    tracer_provider = TracerProvider()
    tracer = tracer_provider.get_tracer("sqlcommenter-test")
    created_at = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)
    stub = StubDatabasePool(created_at)
    repository = CalculationRepository(cast(Any, stub))
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    try:
        with tracer.start_as_current_span("sql-span"):
            await repository.insert_calculation(command, Decimal("3"))
    finally:
        tracer_provider.shutdown()

    sql = stub.fetchval_calls[0][0]
    assert sql.startswith("/*traceparent='00-")
    assert "*/ " in sql
    assert "INSERT INTO calculations" in sql
    assert "RETURNING created_at" in sql


# ---------------------------------------------------------------------------
# Bearer-Authentifizierung des SOAP-Endpunkts
# ---------------------------------------------------------------------------


def _submit_request() -> tuple[bytes, dict[str, str]]:
    """Baut einen gültigen SOAP-Request mit passenden Headern."""
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    return build_submit_request_xml(command), {"Content-Type": "text/xml; charset=utf-8"}


async def test_submit_without_token_returns_401_with_challenge() -> None:
    """Ohne Authorization-Header antwortet der SOAP-Endpunkt mit 401 und Challenge."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    content, headers = _submit_request()

    async with _client(app, authenticated=False) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == (
        'Bearer realm="verteilter-taschenrechner", error="invalid_token"'
    )
    assert response.headers["content-type"].startswith("text/xml")
    assert "Fault" in response.text
    assert "soapenv:Client" in response.text
    assert repository.calls == []
    assert publisher.success == []
    assert publisher.errors == []


async def test_submit_with_expired_token_returns_401() -> None:
    """Ein abgelaufenes Token wird wie ein fehlendes behandelt."""
    expired_issuer = TokenIssuer(issuer=_ISSUER, ttl_seconds=-60)
    app = _make_app(
        FakeRepository([]),
        FakePublisher([]),
        token_validator=_validator_for(expired_issuer),
    )
    content, headers = _submit_request()
    token = expired_issuer.issue(
        subject="7",
        name="ada",
        role="user",
        audience="backend",
    )

    async with _client(app, token=token) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer ")


async def test_submit_with_wrong_audience_returns_401() -> None:
    """Ein Token für einen anderen Empfänger wird abgewiesen."""
    app = _make_app(FakeRepository([]), FakePublisher([]))
    content, headers = _submit_request()

    async with _client(app, token=_token(audience="calcops")) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer ")


async def test_submit_with_guest_role_returns_403() -> None:
    """Eine gültige Identität ohne erlaubte Rolle erhält 403 statt 401."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    content, headers = _submit_request()

    async with _client(app, token=_token(role="guest")) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 403
    assert "Fault" in response.text
    assert "soapenv:Client" in response.text
    assert repository.calls == []
    assert publisher.success == []


async def test_submit_maps_insufficient_scope_to_403() -> None:
    """Ein ``InsufficientScopeError`` des Validators wird zu 403."""
    validator = _RaisingValidator(InsufficientScopeError("Scope fehlt."))
    app = _make_app(FakeRepository([]), FakePublisher([]), token_validator=validator)
    content, headers = _submit_request()

    async with _client(app) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 403
    assert "soapenv:Client" in response.text
    assert validator.calls
    assert validator.calls[0][1] == "backend"


async def test_token_is_checked_before_body_size_limit() -> None:
    """Die Autorisierung greift vor Größenlimit und XML-Validierung."""
    app = _make_app(FakeRepository([]), FakePublisher([]))
    oversized = b"<soapenv:Envelope>" + b"A" * (64 * 1024)

    async with _client(app, authenticated=False) as client:
        response = await client.post(
            "/ws/calculator",
            content=oversized,
            headers={"Content-Type": "text/xml; charset=utf-8"},
        )

    assert response.status_code == 401
    assert "Größenlimit" not in response.text


@pytest.mark.parametrize("role", ["admin", "user"])
async def test_valid_token_identity_reaches_persisted_command(role: str) -> None:
    """``sub``/``name`` des Tokens landen als Eigentümer im gespeicherten Auftrag."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    _install_calc_client(app, FakeCalculationClient(events))
    content, headers = _submit_request()

    token = _token(subject="42", name="Ada Lovelace", role=role)
    async with _client(app, token=token) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 202
    await _await_event(publisher.success_event)
    stored, _result = repository.calls[0]
    assert stored.owner_sub == "42"
    assert stored.owner_name == "Ada Lovelace"


async def test_missing_token_is_rejected_without_injected_validator() -> None:
    """Ohne Injektion baut die App fail-closed einen prüfenden Validator."""
    app = create_backend_app(
        settings=BackendSettings(),
        repository=FakeRepository([]),
        publisher=FakePublisher([]),
        tracer_provider=TracerProvider(),
    )
    content, headers = _submit_request()

    async with _client(app, authenticated=False) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Content-Type-Prüfung des SOAP-Endpunkts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content_type",
    [
        "application/json",
        "application/json; charset=utf-8",
        "text/plain",
        "application/x-www-form-urlencoded",
    ],
)
async def test_submit_with_non_xml_content_type_returns_415_fault(content_type: str) -> None:
    """Ein gesetzter Nicht-XML-Content-Type wird mit 415 und SOAP-Client-Fault abgewiesen."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    calc_client = FakeCalculationClient(events)
    _install_calc_client(app, calc_client)
    content, headers = _submit_request()
    headers["Content-Type"] = content_type

    async with _client(app) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 415
    assert response.headers["content-type"].startswith("text/xml")
    assert "Fault" in response.text
    assert "soapenv:Client" in response.text
    assert calc_client.calls == []
    assert repository.calls == []
    assert publisher.success == []
    assert publisher.errors == []
    assert events == []


@pytest.mark.parametrize(
    "content_type",
    [
        "text/xml",
        "text/xml; charset=utf-8",
        "application/soap+xml",
        "application/soap+xml; charset=utf-8",
    ],
)
async def test_submit_accepts_xml_content_types(content_type: str) -> None:
    """XML-Content-Types (auch mit charset und SOAP-1.2-Typ) werden weiterhin angenommen."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    _install_calc_client(app, FakeCalculationClient(events))
    content, headers = _submit_request()
    headers["Content-Type"] = content_type

    async with _client(app) as client:
        response = await client.post("/ws/calculator", content=content, headers=headers)

    assert response.status_code == 202
    await _await_event(publisher.success_event)
    assert len(repository.calls) == 1


async def test_submit_without_content_type_stays_tolerant() -> None:
    """Fehlt der Content-Type, bleibt der Endpunkt tolerant und verarbeitet den Request."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    _install_calc_client(app, FakeCalculationClient(events))
    content, _headers = _submit_request()

    async with _client(app) as client:
        response = await client.post("/ws/calculator", content=content)

    assert response.status_code == 202
    await _await_event(publisher.success_event)
    assert len(repository.calls) == 1


def test_backend_settings_default_auth_endpoints() -> None:
    """Die Auth-Endpunkte haben die dokumentierten internen Standardwerte."""
    settings = BackendSettings()

    assert settings.auth_jwks_url == "http://frontend:8000/auth/jwks"
    assert settings.auth_issuer == "http://frontend:8000"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
