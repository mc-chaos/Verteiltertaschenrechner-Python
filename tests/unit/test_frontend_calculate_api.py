#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_calculate_api.py
# Testing: pytest tests/unit/test_frontend_calculate_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für ``POST /api/calculate`` im Frontend-Service."""

from decimal import Decimal
from typing import Any, cast

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.users import UserRecord
from services.frontend.mq_reader import BackendComputationError, ResultTimeoutError
from services.frontend.soap_client import BackendSoapClient, SoapTransportError
from services.shared.soap_protocol import (
    SoapClientFaultError,
    SoapEnvelopeError,
    build_soap_fault_xml,
)
from tests.unit.support import (
    ISSUER,
    TEST_TIMEOUT_MS,
    FakeMqReader,
    FakeRecentReader,
    FakeSessionStore,
    FakeSoapClient,
    FakeUserRepository,
    client,
    issuer,
    make_app,
)


async def test_calculate_returns_record_and_calls_services() -> None:
    """Gültige Eingabe erzeugt ID, ruft SOAP und MQ auf und liefert den Datensatz."""
    soap = FakeSoapClient()
    mq = FakeMqReader()
    app = make_app(soap=soap, mq=mq, recent=FakeRecentReader())

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "12.5", "operator": "*", "operand_b": "4"},
        )

    assert response.status_code == 200
    body = cast(dict[str, object], response.json())
    assert body["operand_a"] == "12.5"
    assert body["operator"] == "*"
    assert body["operand_b"] == "4"
    assert body["result"] == "50"

    assert len(soap.commands) == 1
    command = soap.commands[0]
    assert str(command.calculation_id) == body["calculation_id"]
    assert command.operand_a == Decimal("12.5")
    assert mq.calls == [(command.calculation_id, TEST_TIMEOUT_MS)]


async def test_calculate_rejects_division_by_zero_without_soap_call() -> None:
    """Division durch Null wird vor jedem SOAP-Aufruf mit 422 abgewiesen."""
    soap = FakeSoapClient()
    app = make_app(soap=soap)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "/", "operand_b": "0"},
        )

    assert response.status_code == 422
    assert soap.commands == []


async def test_calculate_rejects_invalid_operator_with_422() -> None:
    """Ein unbekannter Operator wird bereits von Pydantic mit 422 abgewiesen."""
    soap = FakeSoapClient()
    app = make_app(soap=soap)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "%", "operand_b": "2"},
        )

    assert response.status_code == 422
    assert soap.commands == []
    body = cast(dict[str, object], response.json())
    assert "detail" in body


async def test_calculate_maps_soap_fault_to_422() -> None:
    """Ein SOAP-Client-Fault des Backends wird auf HTTP 422 abgebildet."""
    soap = FakeSoapClient(error=SoapClientFaultError("soapenv:Client: ungültig"))
    app = make_app(soap=soap)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 422
    body = cast(dict[str, object], response.json())
    assert "soapenv:Client" in str(body["detail"])


async def test_calculate_maps_soap_transport_error_to_502() -> None:
    """Ein Verbindungsfehler zum SOAP-Backend wird auf HTTP 502 abgebildet."""
    soap = FakeSoapClient(error=SoapTransportError("Backend nicht erreichbar"))
    app = make_app(soap=soap)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502


async def test_calculate_maps_soap_envelope_error_to_502() -> None:
    """Ein SOAP-Server-/Envelope-Fehler wird auf HTTP 502 abgebildet."""
    soap = FakeSoapClient(error=SoapEnvelopeError("SOAP Server-Fehler (soapenv:Server)"))
    app = make_app(soap=soap)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502


async def test_calculate_maps_backend_auth_fault_to_502_not_422() -> None:
    """Ein abgelehntes Dienst-Token (401-SOAP-Fault) ergibt 502, nicht 422."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            content=build_soap_fault_xml("soapenv:Client", "Ungültiges Dienst-Token oder Scope."),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = make_app(soap=soap)

        async with client(app) as frontend_client:
            response = await frontend_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 502, response.text
    body = cast(dict[str, object], response.json())
    assert "detail" in body


async def test_calculate_maps_backend_forbidden_fault_to_502() -> None:
    """Ein 403-SOAP-Fault (fehlender Scope) ergibt 502, nicht 422."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            content=build_soap_fault_xml("soapenv:Client", "Scope fehlt."),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = make_app(soap=soap)

        async with client(app) as frontend_client:
            response = await frontend_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 502, response.text
    body = cast(dict[str, object], response.json())
    assert "detail" in body


async def test_calculate_maps_backend_http_401_without_fault_to_502() -> None:
    """Ein nacktes HTTP 401 des Backends gilt als Auth-Fehler (502), nicht als 422."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            content=(
                b'<?xml version="1.0" encoding="utf-8"?>'
                b'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
                b"<soapenv:Body/></soapenv:Envelope>"
            ),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = make_app(soap=soap)

        async with client(app) as frontend_client:
            response = await frontend_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 502, response.text


async def test_calculate_keeps_genuine_client_fault_as_422() -> None:
    """Ein echter Client-Fault (400) bleibt ein 422-Eingabefehler."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            content=build_soap_fault_xml("soapenv:Client", "Null ist nicht erlaubt."),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = make_app(soap=soap)

        async with client(app) as frontend_client:
            response = await frontend_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 422, response.text
    body = cast(dict[str, object], response.json())
    assert "Null ist nicht erlaubt." in str(body["detail"])


async def test_calculate_maps_backend_overload_to_503_with_retry_after() -> None:
    """Ein HTTP-503 des Backends wird auf 503 mit dessen Retry-After abgebildet.

    Das Frontend übernimmt den vom Backend gesendeten Wert exakt, statt ihn
    durch einen eigenen festen Wert zu ersetzen.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            content=build_soap_fault_xml("soapenv:Server", "Backend überlastet."),
            headers={"content-type": "text/xml", "retry-after": "7"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = make_app(soap=soap)

        async with client(app) as frontend_client:
            response = await frontend_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 503
    assert response.headers["retry-after"] == "7"
    assert response.json()["detail"].startswith("Das SOAP-Backend ist überlastet:")


async def test_calculate_falls_back_to_default_retry_after_without_backend_header() -> None:
    """Fehlt am Backend-503 der Retry-After-Header, gilt der Fallback von 5 s."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            503,
            content=build_soap_fault_xml("soapenv:Server", "Backend überlastet."),
            headers={"content-type": "text/xml"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        soap = BackendSoapClient(http_client, "http://backend:8001/ws/calculator")
        app = make_app(soap=soap)

        async with client(app) as frontend_client:
            response = await frontend_client.post(
                "/api/calculate",
                json={"operand_a": "1", "operator": "+", "operand_b": "2"},
            )

    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.json()["detail"].startswith("Das SOAP-Backend ist überlastet:")


async def test_calculate_maps_backend_computation_error_to_502() -> None:
    """Ein ``status=error``-Payload aus dem Stream wird auf HTTP 502 abgebildet."""
    mq = FakeMqReader(error=BackendComputationError("Berechnung fehlgeschlagen"))
    app = make_app(mq=mq)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502


async def test_calculate_maps_result_timeout_to_504() -> None:
    """Ein abgelaufenes XREAD wird auf HTTP 504 abgebildet."""
    mq = FakeMqReader(error=ResultTimeoutError("kein Ergebnis"))
    app = make_app(mq=mq)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 504


def _decode_backend_token(token: str) -> dict[str, Any]:
    """Dekodiert ein vom Frontend ausgestelltes Backend-Token."""
    keys = cast(list[dict[str, Any]], issuer().jwks()["keys"])
    public_key: Any = RSAAlgorithm.from_jwk(keys[0])
    return jwt.decode(
        token,
        public_key,
        algorithms=["RS256"],
        audience="backend",
        issuer=ISSUER,
    )


async def test_calculate_without_session_is_unauthorized() -> None:
    """Ohne Session-Cookie wird ``/api/calculate`` mit 401 abgewiesen."""
    soap = FakeSoapClient()
    app = make_app(soap=soap)

    async with client(app, authenticated=False) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert soap.commands == []


async def test_calculate_rejects_invalid_session() -> None:
    """Eine Session, die der Store nicht kennt (deaktiviert/gelöscht), ergibt 401."""
    soap = FakeSoapClient()
    app = make_app(soap=soap, session_store=FakeSessionStore(identity=None))

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 401
    assert soap.commands == []


async def test_calculate_sends_minted_backend_token_to_soap_client() -> None:
    """Der SOAP-Client erhält ein RS256-Token mit Identität aus Session und Nutzer."""
    soap = FakeSoapClient()
    user = UserRecord(
        user_id=9,
        username="grace",
        role="user",
        password_hash="",
        disabled=False,
    )
    repository = FakeUserRepository([user])
    store = FakeSessionStore(
        SessionIdentity(user_id=9, username="grace", role="user", csrf_secret="csrf-secret")
    )
    app = make_app(soap=soap, user_repository=repository, session_store=store)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 200
    # Eine Session-Abfrage pro Berechnung; kein zusätzliches Nutzer-Laden.
    assert store.get_calls == ["raw-session"]
    assert repository.id_calls == []
    assert len(soap.bearer_tokens) == 1
    payload = _decode_backend_token(soap.bearer_tokens[0])
    assert payload["sub"] == "9"
    assert payload["name"] == "grace"
    assert payload["role"] == "user"
    assert payload["typ"] == "at+jwt"
