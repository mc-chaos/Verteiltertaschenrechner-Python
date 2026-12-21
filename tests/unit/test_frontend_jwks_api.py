#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_jwks_api.py
# Testing: pytest tests/unit/test_frontend_jwks_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für ``GET /auth/jwks`` im Frontend-Service."""

from typing import Any, cast

from services.frontend.app import create_frontend_app
from tests.unit.support import (
    FakeGrpcClient,
    FakeMqReader,
    FakeOtelGateway,
    FakeRecentReader,
    FakeSessionStore,
    FakeUserRepository,
    client,
    frontend_settings,
    issuer,
    make_app,
)


async def test_jwks_endpoint_serves_public_keys_without_auth() -> None:
    """Die JWKS ist ohne Session erreichbar und enthält nur öffentliche Parameter."""
    app = make_app()

    async with client(app, authenticated=False) as http_client:
        response = await http_client.get("/auth/jwks")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = cast(dict[str, Any], response.json())
    assert body == issuer().jwks()
    for key in cast(list[dict[str, Any]], body["keys"]):
        assert set(key) == {"kty", "use", "alg", "kid", "n", "e"}


async def test_jwks_without_bound_issuer_is_unavailable() -> None:
    """Ohne gebundenen Aussteller antwortet der Endpunkt fail-closed mit 503."""
    app = create_frontend_app(
        settings=frontend_settings(),
        grpc_client=FakeGrpcClient(),
        mq_reader=FakeMqReader(),
        recent_reader=FakeRecentReader(),
        otel_gateway=FakeOtelGateway(),
        user_repository=FakeUserRepository(),
        session_store=FakeSessionStore(),
        token_issuer=None,
    )

    async with client(app, authenticated=False) as http_client:
        response = await http_client.get("/auth/jwks")

    assert response.status_code == 503
