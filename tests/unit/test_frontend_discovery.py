#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_discovery.py
# Testing: pytest tests/unit/test_frontend_discovery.py
# Frameworks: ruff, pytest
"""Unit-Tests für die OIDC-Discovery des Frontend-BFF.

Der OTel-Collector ermittelt die JWKS des Token-Aussteller üblicherweise über
``GET /.well-known/openid-configuration``. Der Issuer ist Eigentum des
injizierten ``TokenIssuer``. Die Tests beschreiben Endpunkt und Property
bewusst vor ihrer Implementierung (RED); es gibt keinen Netzwerkzugriff.
"""

from __future__ import annotations

from functools import cache
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.config import FrontendSettings

_DISCOVERY = "/.well-known/openid-configuration"
_ISSUER = "https://auth.example.test"
_ISSUER_WITH_SLASH = "https://auth.example.test/"
_client_credential = "otlp-super-secret"


@cache
def _token_issuer(issuer: str = _ISSUER) -> TokenIssuer:
    """Liefert den echten Aussteller je ``iss``-Wert einmalig (RSA-Erzeugung ist teuer)."""
    return TokenIssuer(issuer=issuer, ttl_seconds=60)


def _settings() -> FrontendSettings:
    """Baut Settings ohne Relay, Export und Instrumentierung."""
    return FrontendSettings(
        otlp_client_secret=_client_credential,
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
    )


def _make_app(*, token_issuer: TokenIssuer | None = None) -> FastAPI:
    """Baut eine App; der Token-Aussteller wird nur bei Bedarf gebunden."""
    return create_frontend_app(settings=_settings(), token_issuer=token_issuer)


def _client(app: FastAPI) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client ohne Session-Cookie und ohne Netzwerk-Socket."""
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def _json_body(response: httpx.Response) -> dict[str, Any]:
    """Liefert den JSON-Body als Objekt."""
    return cast(dict[str, Any], response.json())


def _all_keys(value: Any) -> set[str]:
    """Sammelt alle Objekt-Schlüssel rekursiv aus einem JSON-Wert."""
    if isinstance(value, dict):
        found: set[str] = set()
        for key, item in cast(dict[str, Any], value).items():
            found.add(key)
            found |= _all_keys(item)
        return found
    if isinstance(value, list):
        nested: set[str] = set()
        for item in cast(list[Any], value):
            nested |= _all_keys(item)
        return nested
    return set()


@pytest.mark.parametrize("issuer", [_ISSUER, _ISSUER_WITH_SLASH])
def test_token_issuer_exposes_configured_issuer(issuer: str) -> None:
    """``TokenIssuer.issuer`` liefert den konfigurierten ``iss``-Wert unverändert.

    Der Zugriff läuft über ``cast(Any, ...)``, damit die Datei schon vor der
    Implementierung der Property typgeprüft (pyright) bleibt.
    """
    assert cast(Any, _token_issuer(issuer)).issuer == issuer


async def test_discovery_document_describes_frontend_as_oidc_issuer() -> None:
    """Ohne Session liefert der Endpunkt 200 mit allen vom Collector benötigten Feldern."""
    app = _make_app(token_issuer=_token_issuer())

    async with _client(app) as client:
        response = await client.get(_DISCOVERY)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    body = _json_body(response)
    assert body["issuer"] == _ISSUER
    assert body["jwks_uri"] == f"{_ISSUER}/auth/jwks"
    assert body["token_endpoint"] == f"{_ISSUER}/auth/workload-token"
    assert "client_credentials" in body["grant_types_supported"]
    assert body["id_token_signing_alg_values_supported"] == ["RS256"]


async def test_discovery_echoes_issuer_without_normalizing_trailing_slash() -> None:
    """Der Issuer wird exakt gespiegelt; die URIs sind wörtliche Verkettungen."""
    app = _make_app(token_issuer=_token_issuer(_ISSUER_WITH_SLASH))

    async with _client(app) as client:
        response = await client.get(_DISCOVERY)

    assert response.status_code == 200
    body = _json_body(response)
    assert body["issuer"] == _ISSUER_WITH_SLASH
    assert body["jwks_uri"] == f"{_ISSUER_WITH_SLASH}/auth/jwks"
    assert body["token_endpoint"] == f"{_ISSUER_WITH_SLASH}/auth/workload-token"


async def test_discovery_exposes_no_keys_or_secrets() -> None:
    """Das Dokument enthält weder JWKS-Schlüsselmaterial noch Client-Secrets."""
    app = _make_app(token_issuer=_token_issuer())

    async with _client(app) as client:
        response = await client.get(_DISCOVERY)

    assert response.status_code == 200
    body = _json_body(response)
    assert _client_credential not in response.text
    assert "BEGIN" not in response.text
    assert _all_keys(body).isdisjoint({"keys", "n", "e", "kid", "d", "p", "q"})


async def test_discovery_without_bound_token_issuer_fails_closed_with_503() -> None:
    """Ohne gebundenen Token-Aussteller antwortet der Endpunkt wie /auth/jwks mit 503."""
    app = _make_app(token_issuer=None)

    async with _client(app) as client:
        response = await client.get(_DISCOVERY)

    assert response.status_code == 503
    body = _json_body(response)
    detail = body.get("detail")
    assert isinstance(detail, str) and detail.strip()
    assert "jwks_uri" not in body
    assert "issuer" not in body
