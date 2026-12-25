#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_calculate_api.py
# Testing: pytest tests/unit/test_frontend_calculate_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für ``POST /api/calculate`` im Frontend-Service."""

from decimal import Decimal
from typing import Any, cast

import jwt
from jwt.algorithms import RSAAlgorithm

from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.users import UserRecord
from services.frontend.grpc_client import (
    GrpcAuthError,
    GrpcClientError,
    GrpcInternalError,
    GrpcProtocolError,
    GrpcTransportError,
    GrpcUnavailableError,
)
from services.frontend.mq_reader import BackendComputationError, ResultTimeoutError
from tests.unit.support import (
    ISSUER,
    TEST_TIMEOUT_MS,
    FakeGrpcClient,
    FakeMqReader,
    FakeRecentReader,
    FakeSessionStore,
    FakeUserRepository,
    client,
    issuer,
    make_app,
)


async def test_calculate_returns_record_and_calls_services() -> None:
    """Gültige Eingabe erzeugt ID, ruft gRPC und MQ auf und liefert den Datensatz."""
    grpc_client = FakeGrpcClient()
    mq = FakeMqReader()
    app = make_app(grpc_client=grpc_client, mq=mq, recent=FakeRecentReader())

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

    assert len(grpc_client.commands) == 1
    command = grpc_client.commands[0]
    assert str(command.calculation_id) == body["calculation_id"]
    assert command.operand_a == Decimal("12.5")
    assert mq.calls == [(command.calculation_id, TEST_TIMEOUT_MS)]


async def test_calculate_rejects_division_by_zero_without_grpc_call() -> None:
    """Division durch Null wird vor jedem gRPC-Aufruf mit 422 abgewiesen."""
    grpc_client = FakeGrpcClient()
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "/", "operand_b": "0"},
        )

    assert response.status_code == 422
    assert grpc_client.commands == []


async def test_calculate_rejects_invalid_operator_with_422() -> None:
    """Ein unbekannter Operator wird bereits von Pydantic mit 422 abgewiesen."""
    grpc_client = FakeGrpcClient()
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "%", "operand_b": "2"},
        )

    assert response.status_code == 422
    assert grpc_client.commands == []
    body = cast(dict[str, object], response.json())
    assert "detail" in body


async def test_calculate_maps_grpc_client_error_to_422() -> None:
    """Ein ``GrpcClientError`` (INVALID_ARGUMENT) des Backends wird auf HTTP 422 abgebildet."""
    grpc_client = FakeGrpcClient(error=GrpcClientError("ungültige Eingabe"))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 422
    body = cast(dict[str, object], response.json())
    assert "ungültige Eingabe" in str(body["detail"])


async def test_calculate_maps_grpc_unavailable_to_503_with_retry_after() -> None:
    """Ein ``GrpcUnavailableError`` mit RetryInfo wird auf 503 mit ``Retry-After`` abgebildet."""
    grpc_client = FakeGrpcClient(error=GrpcUnavailableError("Backend überlastet", retry_after=7))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 503
    assert response.headers["retry-after"] == "7"
    assert response.json()["detail"].startswith("Das Backend ist überlastet:")


async def test_calculate_falls_back_to_default_retry_after_without_retry_info() -> None:
    """Fehlt die RetryInfo, gilt der Fallback von 5 Sekunden."""
    grpc_client = FakeGrpcClient(error=GrpcUnavailableError("Backend überlastet"))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"


async def test_calculate_maps_backend_auth_error_to_502_not_422() -> None:
    """Ein abgelehntes Dienst-Token (UNAUTHENTICATED) ergibt 502, nicht 422."""
    grpc_client = FakeGrpcClient(error=GrpcAuthError("Ungültiges Dienst-Token oder Scope."))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502, response.text
    body = cast(dict[str, object], response.json())
    assert "detail" in body


async def test_calculate_maps_backend_forbidden_to_502() -> None:
    """Ein PERMISSION_DENIED (fehlender Scope) ergibt 502, nicht 422."""
    grpc_client = FakeGrpcClient(error=GrpcAuthError("Scope fehlt."))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502, response.text


async def test_calculate_maps_grpc_internal_error_to_502() -> None:
    """Ein ``GrpcInternalError`` wird auf HTTP 502 abgebildet."""
    grpc_client = FakeGrpcClient(error=GrpcInternalError("Serverfehler"))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502, response.text


async def test_calculate_maps_grpc_transport_error_to_502() -> None:
    """Ein ``GrpcTransportError`` wird auf HTTP 502 abgebildet."""
    grpc_client = FakeGrpcClient(error=GrpcTransportError("Backend nicht erreichbar"))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502, response.text


async def test_calculate_maps_grpc_protocol_error_to_502() -> None:
    """Ein ``GrpcProtocolError`` (unpassende Antwort-ID) wird auf HTTP 502 abgebildet."""
    grpc_client = FakeGrpcClient(error=GrpcProtocolError("Andere calculation_id bestätigt."))
    app = make_app(grpc_client=grpc_client)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 502, response.text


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
    grpc_client = FakeGrpcClient()
    app = make_app(grpc_client=grpc_client)

    async with client(app, authenticated=False) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert grpc_client.commands == []


async def test_calculate_rejects_invalid_session() -> None:
    """Eine Session, die der Store nicht kennt (deaktiviert/gelöscht), ergibt 401."""
    grpc_client = FakeGrpcClient()
    app = make_app(grpc_client=grpc_client, session_store=FakeSessionStore(identity=None))

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 401
    assert grpc_client.commands == []


async def test_calculate_sends_minted_backend_token_to_grpc_client() -> None:
    """Der gRPC-Client erhält ein RS256-Token mit Identität aus Session und Nutzer."""
    grpc_client = FakeGrpcClient()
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
    app = make_app(grpc_client=grpc_client, user_repository=repository, session_store=store)

    async with client(app) as http_client:
        response = await http_client.post(
            "/api/calculate",
            json={"operand_a": "1", "operator": "+", "operand_b": "2"},
        )

    assert response.status_code == 200
    # Eine Session-Abfrage pro Berechnung; kein zusätzliches Nutzer-Laden.
    assert store.get_calls == ["raw-session"]
    assert repository.id_calls == []
    assert len(grpc_client.bearer_tokens) == 1
    payload = _decode_backend_token(grpc_client.bearer_tokens[0])
    assert payload["sub"] == "9"
    assert payload["name"] == "grace"
    assert payload["role"] == "user"
    assert payload["typ"] == "at+jwt"
