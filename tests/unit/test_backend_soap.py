#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_backend_soap.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Unit-Tests für den SOAP-Backend-Service, den Async-Worker und die Datenbank.

Die Tests nutzen ASGI-``httpx``-Clients, Fake-Repositorys und Fake-Publisher,
damit weder PostgreSQL noch Redis für die schnellen Unit-Tests benötigt werden.
"""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider

from services.backend.app import create_backend_app
from services.backend.config import BackendSettings
from services.shared.models import CalculationRecord, SubmitCalculationCommand
from services.shared.soap_protocol import (
    SOAP_ACTION_SUBMIT,
    build_submit_request_xml,
)

_CALCULATION_ID = UUID("550e8400-e29b-41d4-a716-446655440000")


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


def _make_app(repository: FakeRepository, publisher: FakePublisher) -> Any:
    """Erzeugt die Backend-App mit Fakes und einem isolierten TracerProvider."""
    return create_backend_app(
        settings=BackendSettings(),
        repository=repository,
        publisher=publisher,
        tracer_provider=TracerProvider(),
    )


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
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_wsdl_endpoint_serves_submit_calculation_definition() -> None:
    """``GET /ws/calculator.wsdl`` liefert eine gültige WSDL-1.1-Beschreibung."""
    app = _make_app(FakeRepository([]), FakePublisher([]))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/ws/calculator.wsdl")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/xml")
    assert "SubmitCalculation" in response.text
    assert "CalculatorSoapService" in response.text
    assert "urn:verteilter-taschenrechner:soap:v1" in response.text


async def test_submit_accepts_and_persists_before_publishing() -> None:
    """Gültiger SOAP-Request liefert 202, schreibt zuerst in die DB und dann in MQ."""
    events: list[str] = []
    repository = FakeRepository(events)
    publisher = FakePublisher(events)
    app = _make_app(repository, publisher)
    command = SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="12.5",
        operator="*",
        operand_b="4",
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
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
    assert events == ["insert", "publish_success"]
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
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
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
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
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
    assert events == ["insert", "publish_error"]
    assert handled == []
    assert not any(task for task in app.state.worker_tasks if not task.done())


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
