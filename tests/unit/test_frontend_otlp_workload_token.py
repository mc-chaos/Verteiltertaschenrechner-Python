#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_otlp_workload_token.py
# Testing: pytest tests/unit/test_frontend_otlp_workload_token.py
# Frameworks: ruff, pytest
"""Unit-Tests für ``POST /auth/workload-token`` des Frontend-BFF.

Der Endpunkt stellt kurzlebigen OTLP-Sendern Workload-Tokens aus. Die Tests
beschreiben ihn bewusst vor seiner Implementierung (RED): Sie injizieren
Settings aus einer kontrollierten Umgebung und einen echten ``TokenIssuer``;
es gibt keinen Netzwerkzugriff.
"""

from __future__ import annotations

from functools import cache
from typing import Any, cast

import httpx
import jwt
import pytest
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm

from services.frontend.app import create_frontend_app
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.config import FrontendSettings
from tests.unit.support import json_body as _json_body

_ENDPOINT = "/auth/workload-token"
_ISSUER = "http://frontend:8000"
_CLIENT_ID = "otlp-sender"
_CLIENT_CREDENTIAL = "otlp-super-secret"
_PREVIOUS_CREDENTIAL = "otlp-super-secret-alt"
_COLLECTOR_AUDIENCE = "otlp-collector"
_EXPORT_SCOPE = "otlp.export"
_GRANT_TYPE = "client_credentials"

_INVALID_CREDENTIAL_CASES: list[dict[str, str | None]] = [
    {"client_id": "falsche-client-id"},
    {"client_secret": "falsches-secret"},
    {"client_secret": None},
    {"client_id": None},
    {"client_secret": ""},
]


@cache
def _token_issuer() -> TokenIssuer:
    """Erzeugt einmalig den echten Aussteller mit festem Schlüssel der Sitzung."""
    return TokenIssuer(issuer=_ISSUER, ttl_seconds=60)


class RecordingTokenIssuer:
    """Delegiert an den echten Aussteller und protokolliert jede Ausstellung."""

    def __init__(self, delegate: TokenIssuer) -> None:
        """Speichert den Aussteller und initialisiert das Protokoll."""
        self._delegate = delegate
        self.issued: list[dict[str, Any]] = []

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Zeichnet die Parameter auf und stellt das echte Token aus."""
        self.issued.append(
            {
                "subject": subject,
                "name": name,
                "role": role,
                "audience": audience,
                "scope": scope,
            }
        )
        return self._delegate.issue(
            subject=subject,
            name=name,
            role=role,
            audience=audience,
            scope=scope,
        )

    def jwks(self) -> dict[str, Any]:
        """Liefert die JWKS des echten Ausstellers."""
        return self._delegate.jwks()

    @property
    def ttl_seconds(self) -> int:
        """Reicht die Lebensdauer des echten Ausstellers durch."""
        return self._delegate.ttl_seconds


def _settings(
    monkeypatch: pytest.MonkeyPatch,
    *,
    configured: bool = True,
    previous_secret: str | None = None,
) -> FrontendSettings:
    """Baut Settings aus kontrollierter Umgebung ohne Relay, Export und Instrumentierung.

    ``previous_secret`` wird nur gesetzt, wenn es übergeben wird; ``None``
    entfernt die Variable, damit kein Wert aus der Laufumgebung durchsickert.
    """
    monkeypatch.setenv("OTEL_GRPC_RELAY", "0")
    monkeypatch.setenv("OTEL_TRACE_EXPORT", "0")
    monkeypatch.setenv("OTEL_INSTRUMENTATION", "0")
    if previous_secret is None:
        monkeypatch.delenv("OTLP_CLIENT_SECRET_PREVIOUS", raising=False)
    else:
        monkeypatch.setenv("OTLP_CLIENT_SECRET_PREVIOUS", previous_secret)
    if configured:
        monkeypatch.setenv("OTLP_CLIENT_ID", _CLIENT_ID)
        monkeypatch.setenv("OTLP_CLIENT_SECRET", _CLIENT_CREDENTIAL)
    else:
        monkeypatch.delenv("OTLP_CLIENT_ID", raising=False)
        monkeypatch.delenv("OTLP_CLIENT_SECRET", raising=False)
    return FrontendSettings.from_env()


def _make_app(
    monkeypatch: pytest.MonkeyPatch,
    *,
    configured: bool = True,
    previous_secret: str | None = None,
) -> tuple[FastAPI, RecordingTokenIssuer]:
    """Baut eine App mit Umgebungs-Settings und einem protokollierenden Aussteller."""
    issuer = RecordingTokenIssuer(_token_issuer())
    app = create_frontend_app(
        settings=_settings(
            monkeypatch,
            configured=configured,
            previous_secret=previous_secret,
        ),
        token_issuer=issuer,
    )
    return app, issuer


def _client(app: FastAPI) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client ohne echten Netzwerk-Socket."""
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def _form(**overrides: str | None) -> dict[str, str]:
    """Baut den Form-Body; ``None`` entfernt ein Feld, der Rest überschreibt es."""
    fields: dict[str, str | None] = {
        "grant_type": _GRANT_TYPE,
        "client_id": _CLIENT_ID,
        "client_secret": _CLIENT_CREDENTIAL,
    }
    fields.update(overrides)
    return {key: value for key, value in fields.items() if value is not None}


def _oauth_error(response: httpx.Response) -> tuple[str, str]:
    """Liefert OAuth-Fehlercode und nicht-leere deutsche Beschreibung.

    Der OAuth-Fehlerbody laut RFC 6749 §5.2 enthält ``error`` und
    ``error_description``; das FastAPI-Format mit ``detail`` ist unzulässig.
    """
    body = _json_body(response)
    assert "detail" not in body, f"FastAPI-detail statt OAuth-Fehlerformat: {body}"
    error = body.get("error")
    description = body.get("error_description")
    assert isinstance(error, str) and error, f"Erwartet OAuth-Fehlercode: {body}"
    assert isinstance(description, str) and description.strip(), (
        f"Erwartet deutsche Fehlerbeschreibung: {body}"
    )
    return error, description


def _assert_token_error_headers(response: httpx.Response) -> None:
    """Token-Fehlerantworten dürfen laut RFC 6749 §5.1/§5.2 nicht zwischengespeichert werden."""
    assert response.headers.get("cache-control") == "no-store", response.headers
    assert response.headers.get("pragma") == "no-cache", response.headers


def _public_key(jwks: dict[str, Any], kid: str) -> Any:
    """Baut den öffentlichen Prüfschlüssel für einen ``kid`` aus der JWKS."""
    keys = cast(list[dict[str, Any]], jwks["keys"])
    matching = [key for key in keys if key.get("kid") == kid]
    assert len(matching) == 1, "Die JWKS muss genau einen Schlüssel zum kid enthalten."
    return RSAAlgorithm.from_jwk(matching[0])


async def test_workload_token_returns_verifiable_collector_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Gültige Client-Credentials liefern ein Bearer-Token mit Collector-Bindung."""
    app, issuer = _make_app(monkeypatch)

    async with _client(app) as client:
        response = await client.post(_ENDPOINT, data=_form())
        jwks_response = await client.get("/auth/jwks")

    assert response.status_code == 200
    body = _json_body(response)
    assert body["token_type"] == "Bearer"
    expires_in = body["expires_in"]
    assert isinstance(expires_in, int) and not isinstance(expires_in, bool)
    assert expires_in > 0
    token = body["access_token"]
    assert isinstance(token, str) and token.count(".") == 2
    assert _CLIENT_CREDENTIAL not in response.text
    assert len(issuer.issued) == 1

    assert jwks_response.status_code == 200
    jwks = _json_body(jwks_response)
    kid = cast(str, jwt.get_unverified_header(token)["kid"])
    payload = jwt.decode(
        token,
        _public_key(jwks, kid),
        algorithms=["RS256"],
        audience=_COLLECTOR_AUDIENCE,
        issuer=_ISSUER,
    )
    assert payload["aud"] == _COLLECTOR_AUDIENCE
    assert payload["scope"] == _EXPORT_SCOPE
    assert payload["typ"] == "at+jwt"
    subject = payload["sub"]
    assert isinstance(subject, str) and _CLIENT_ID in subject


async def test_workload_token_success_response_is_not_cacheable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Eine Token-Antwort darf laut RFC 6749 weder gespeichert noch zwischengespeichert werden."""
    app, _ = _make_app(monkeypatch)

    async with _client(app) as client:
        response = await client.post(_ENDPOINT, data=_form())

    assert response.status_code == 200, response.text
    assert _json_body(response)["access_token"]
    assert response.headers.get("cache-control") == "no-store"
    assert response.headers.get("pragma") == "no-cache"


async def test_invalid_client_credentials_return_uniform_401_without_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Falsche, leere oder fehlende Credentials ergeben 401 mit identischer Meldung."""
    app, issuer = _make_app(monkeypatch)
    errors: list[tuple[str, str]] = []

    async with _client(app) as client:
        for overrides in _INVALID_CREDENTIAL_CASES:
            response = await client.post(_ENDPOINT, data=_form(**overrides))

            assert response.status_code == 401, f"Fall {overrides}: {response.text}"
            assert "access_token" not in _json_body(response)
            assert _CLIENT_CREDENTIAL not in response.text
            for value in overrides.values():
                if value:
                    assert value not in response.text
            errors.append(_oauth_error(response))
            assert response.headers.get("www-authenticate") == "Bearer", response.headers
            _assert_token_error_headers(response)

    assert {error for error, _ in errors} == {"invalid_client"}, errors
    descriptions = {description for _, description in errors}
    assert len(descriptions) == 1, f"Fehlermeldungen müssen einheitlich sein: {errors}"
    assert issuer.issued == []


@pytest.mark.parametrize("grant_type", [None, "password", "authorization_code"])
async def test_wrong_or_missing_grant_type_returns_400(
    monkeypatch: pytest.MonkeyPatch,
    grant_type: str | None,
) -> None:
    """Ein falscher oder fehlender ``grant_type`` wird mit 400 abgewiesen."""
    app, issuer = _make_app(monkeypatch)

    async with _client(app) as client:
        response = await client.post(_ENDPOINT, data=_form(grant_type=grant_type))

    assert response.status_code == 400
    assert "access_token" not in _json_body(response)
    assert _CLIENT_CREDENTIAL not in response.text
    error, _ = _oauth_error(response)
    assert error == "invalid_request"
    _assert_token_error_headers(response)
    assert issuer.issued == []


@pytest.mark.parametrize(
    ("padding", "expected_status"),
    [(16, 200), (1024 * 1024, 413)],
    ids=["normaler-body", "uebergrosser-body"],
)
async def test_workload_token_enforces_body_size_limit(
    monkeypatch: pytest.MonkeyPatch,
    padding: int,
    expected_status: int,
) -> None:
    """Ein übergroßer Body wird mit 413 abgewiesen, ein normaler bleibt beim alten Status."""
    app, _ = _make_app(monkeypatch)

    async with _client(app) as client:
        response = await client.post(_ENDPOINT, data=_form(padding="x" * padding))

    assert response.status_code == expected_status, response.text


async def test_unconfigured_client_credentials_fail_closed_with_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne ``OTLP_CLIENT_*`` antwortet der Endpunkt 503 und stellt nie ein Token aus."""
    app, issuer = _make_app(monkeypatch, configured=False)

    async with _client(app) as client:
        response = await client.post(_ENDPOINT, data=_form())

    assert response.status_code == 503
    assert "access_token" not in _json_body(response)
    assert _CLIENT_CREDENTIAL not in response.text
    error, _ = _oauth_error(response)
    assert error in {"temporarily_unavailable", "server_error"}, error
    _assert_token_error_headers(response)
    assert issuer.issued == []


async def test_previous_client_secret_is_accepted_during_rotation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Während einer Rotation wird neben dem neuen auch das alte Secret akzeptiert."""
    app, issuer = _make_app(monkeypatch, previous_secret=_PREVIOUS_CREDENTIAL)

    async with _client(app) as client:
        response = await client.post(
            _ENDPOINT,
            data=_form(client_secret=_PREVIOUS_CREDENTIAL),
        )

    assert response.status_code == 200, response.text
    assert _json_body(response)["access_token"]
    assert _PREVIOUS_CREDENTIAL not in response.text
    assert len(issuer.issued) == 1


async def test_previous_client_secret_is_rejected_without_rotation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne ``OTLP_CLIENT_SECRET_PREVIOUS`` gilt ausschließlich das aktuelle Secret."""
    app, issuer = _make_app(monkeypatch)

    async with _client(app) as client:
        response = await client.post(
            _ENDPOINT,
            data=_form(client_secret=_PREVIOUS_CREDENTIAL),
        )

    assert response.status_code == 401, response.text
    assert "access_token" not in _json_body(response)
    assert _PREVIOUS_CREDENTIAL not in response.text
    assert _CLIENT_CREDENTIAL not in response.text
    error, _ = _oauth_error(response)
    assert error == "invalid_client"
    assert response.headers.get("www-authenticate") == "Bearer", response.headers
    _assert_token_error_headers(response)
    assert issuer.issued == []


@pytest.mark.parametrize(
    "previous_secret",
    [None, _PREVIOUS_CREDENTIAL],
    ids=["ohne-rotation", "mit-rotation"],
)
async def test_current_client_secret_is_accepted_regardless_of_rotation(
    monkeypatch: pytest.MonkeyPatch,
    previous_secret: str | None,
) -> None:
    """Das aktuelle Secret funktioniert immer, unabhängig von einer Rotation."""
    app, issuer = _make_app(monkeypatch, previous_secret=previous_secret)

    async with _client(app) as client:
        response = await client.post(_ENDPOINT, data=_form())

    assert response.status_code == 200, response.text
    assert _json_body(response)["access_token"]
    assert len(issuer.issued) == 1


async def test_empty_previous_client_secret_does_not_authenticate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein leerer Previous-Wert darf kein leeres Secret akzeptieren."""
    app, issuer = _make_app(monkeypatch, previous_secret="")

    async with _client(app) as client:
        response = await client.post(_ENDPOINT, data=_form(client_secret=""))

    assert response.status_code == 401, response.text
    assert "access_token" not in _json_body(response)
    error, _ = _oauth_error(response)
    assert error == "invalid_client"
    _assert_token_error_headers(response)
    assert issuer.issued == []
