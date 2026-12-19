#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_soap_client.py
# Testing: pytest tests/unit/test_frontend_soap_client.py
# Frameworks: ruff, pytest
"""Unit-Tests für :class:`BackendSoapClient` im Frontend-Service."""

from uuid import uuid4

import httpx
import pytest

from services.frontend.soap_client import BackendSoapClient, SoapTransportError
from services.shared.models import SubmitCalculationCommand
from services.shared.soap_protocol import (
    SOAP_ACTION_SUBMIT,
    SoapClientFaultError,
    SoapEnvelopeError,
    build_soap_fault_xml,
    build_submit_response_xml,
)

_BEARER_VALUE = "test-bearer-token"


async def test_soap_client_sends_envelope_and_accepts_202() -> None:
    """Der SOAP-Client sendet korrekte Header und akzeptiert 202."""
    calculation_id = uuid4()
    command = SubmitCalculationCommand(
        calculation_id=calculation_id,
        operand_a="12.5",
        operator="*",
        operand_b="4",
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            202,
            content=build_submit_response_xml(calculation_id),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap_client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        await soap_client.submit_calculation(command, _BEARER_VALUE)

    assert len(captured) == 1
    request = captured[0]
    assert request.method == "POST"
    assert str(request.url) == "http://backend:8001/ws/calculator"
    assert request.headers["authorization"] == f"Bearer {_BEARER_VALUE}"
    assert request.headers["soapaction"] == f'"{SOAP_ACTION_SUBMIT}"'
    assert "text/xml" in request.headers["content-type"]
    assert str(calculation_id).encode() in request.content
    assert b"12.5" in request.content


async def test_soap_client_maps_fault_response_to_client_fault() -> None:
    """Eine SOAP-Fault-Antwort wird als ``SoapClientFaultError`` weitergereicht."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            content=build_soap_fault_xml("soapenv:Client", "Null ist nicht erlaubt."),
            headers={"content-type": "text/xml"},
        )

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap_client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapClientFaultError):
            await soap_client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_does_not_classify_auth_fault_as_client_fault() -> None:
    """Ein 401-Auth-Fault ist kein fachlicher Client-Fault (kein 422)."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            content=build_soap_fault_xml("soapenv:Client", "Ungültiges Dienst-Token."),
            headers={"content-type": "text/xml"},
        )

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    error: Exception | None = None
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap_client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        try:
            await soap_client.submit_calculation(command, _BEARER_VALUE)
        except Exception as exc:  # jede Fehlerklasse außer Client-Fault ist zulässig
            error = exc

    assert error is not None, "Ein 401-Auth-Fault muss einen Fehler auslösen."
    assert not isinstance(error, SoapClientFaultError), (
        f"Ein 401-Auth-Fault wurde als fachlicher Client-Fault klassifiziert: {error!r}"
    )


async def test_soap_client_maps_server_fault_to_envelope_error() -> None:
    """Ein ``soapenv:Server``-Fault wird als ``SoapEnvelopeError`` (502) gemeldet."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            content=build_soap_fault_xml("soapenv:Server", "Backend ausgefallen."),
            headers={"content-type": "text/xml"},
        )

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap_client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapEnvelopeError, match="Server-Fehler"):
            await soap_client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_maps_connection_error_to_transport_error() -> None:
    """Ein Verbindungsfehler wird als ``SoapTransportError`` gemeldet."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Verbindung fehlgeschlagen", request=request)

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap_client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapTransportError):
            await soap_client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_rejects_malformed_response_envelope() -> None:
    """Eine strukturell ungültige SOAP-Antwort wird als Envelope-Fehler gemeldet."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, content=b"<kein-soap/>")

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap_client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapEnvelopeError):
            await soap_client.submit_calculation(command, _BEARER_VALUE)


async def test_soap_client_rejects_unexpected_status() -> None:
    """Eine gültige Antwort mit unerwartetem Statuscode gilt als Protokollfehler."""

    command = SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="1",
        operator="+",
        operand_b="2",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=build_submit_response_xml(command.calculation_id))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap_client = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        with pytest.raises(SoapEnvelopeError):
            await soap_client.submit_calculation(command, _BEARER_VALUE)
