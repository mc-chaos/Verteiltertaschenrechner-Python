#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_token_exchange.py
# Testing: pytest tests/unit/test_frontend_token_exchange.py
# Frameworks: ruff, pytest
"""Unit-Tests für den RFC-8693-Token-Exchange des Frontend-BFF.

Der Backend-Worker braucht ein calcops-Token, ohne dass ein Client-Secret oder
das Subjekt-Token unverändert weitergereicht wird. Der BFF tauscht deshalb ein
gültiges Backend-Access-Token gegen ein neues, auf ``aud=calcops`` verengtes
Access-Token mit ``scope=invoke``. Die Tests bauen die App mit einem echten
:class:`TokenIssuer` und laufen ohne Netzwerk über ``httpx.ASGITransport``.
"""

from __future__ import annotations

from typing import Any, cast

import httpx
import jwt
import pytest
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm

import services.frontend.auth.tokens as tokens_module
from services.frontend.app import create_frontend_app
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.config import FrontendSettings

_ISSUER = "http://frontend:8000"
_OTHER_ISSUER = "http://frontend-other:8000"
_BACKEND = "backend"
_CALCOPS = "calcops"
_SUBJECT = "42"
_ROLE = "admin"
_EXCHANGE_PATH = "/auth/token-exchange"
_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange"
_ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
_client_credential = "client-secret-super-geheim"


def _issuer(*, issuer: str = _ISSUER, ttl_seconds: int = 60) -> TokenIssuer:
    """Erzeugt einen frischen Test-Aussteller."""
    return TokenIssuer(issuer=issuer, ttl_seconds=ttl_seconds)


def _settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und Instrumentierung."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
    )


def _app(issuer: TokenIssuer | None = None) -> FastAPI:
    """Baut eine Frontend-App mit echtem Token-Aussteller und ohne Randdienste."""
    return create_frontend_app(
        settings=_settings(),
        token_issuer=issuer if issuer is not None else _issuer(),
    )


def _client(app: FastAPI) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client ohne echten Netzwerk-Socket."""
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def _subject_token(
    issuer: TokenIssuer,
    *,
    subject: str = _SUBJECT,
    role: str = _ROLE,
    audience: str = _BACKEND,
) -> str:
    """Stellt ein Access-Token des Backend-Audience aus."""
    return issuer.issue(
        subject=subject,
        name="Ada Lovelace",
        role=role,
        audience=audience,
    )


def _form(
    subject_token: str | None,
    *,
    grant_type: str | None = _GRANT_TYPE,
    subject_token_type: str | None = _ACCESS_TOKEN_TYPE,
    audience: str | None = _CALCOPS,
    scope: str | None = None,
) -> dict[str, str]:
    """Baut den Form-Body; ``None`` lässt das jeweilige Feld weg."""
    data: dict[str, str] = {}
    for key, value in (
        ("grant_type", grant_type),
        ("subject_token", subject_token),
        ("subject_token_type", subject_token_type),
        ("audience", audience),
        ("scope", scope),
    ):
        if value is not None:
            data[key] = value
    return data


def _assert_error(response: httpx.Response, status_code: int, error: str) -> None:
    """Prüft Status und einheitlichen Fehler-Body exakt."""
    assert response.status_code == status_code, response.text
    assert response.json() == {"error": error}


def _public_key(response: httpx.Response) -> Any:
    """Liest den öffentlichen Prüfschlüssel aus der JWKS-Antwort."""
    assert response.status_code == 200
    keys = cast(list[dict[str, Any]], response.json()["keys"])
    assert len(keys) == 1
    return RSAAlgorithm.from_jwk(keys[0])


# ---------------------------------------------------------------------------
# Erfolgsfall
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("scope", [None, "invoke"])
async def test_token_exchange_issues_calcops_token(scope: str | None) -> None:
    """Ein Backend-Token wird gegen ein calcops-Token mit Scope invoke getauscht."""
    issuer = _issuer()
    app = _app(issuer)
    subject_token = _subject_token(issuer)

    async with _client(app) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(subject_token, scope=scope))
        jwks = await client.get("/auth/jwks")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["issued_token_type"] == _ACCESS_TOKEN_TYPE
    assert body["token_type"] == "Bearer"
    assert body["scope"] == "invoke"
    assert isinstance(body["expires_in"], int)
    assert body["expires_in"] > 0

    token = body["access_token"]
    assert token != subject_token
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "RS256"
    assert header["kid"] == issuer.kid
    claims = jwt.decode(
        token,
        _public_key(jwks),
        algorithms=["RS256"],
        audience=_CALCOPS,
        issuer=_ISSUER,
    )
    assert claims["typ"] == "at+jwt"
    assert claims["scope"] == "invoke"
    assert claims["sub"] == _SUBJECT
    assert claims["role"] == _ROLE


# ---------------------------------------------------------------------------
# Ungültiges Subjekt-Token: einheitlich 401 invalid_token
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("subject_token", [None, "", "kein-jwt"], ids=["fehlt", "leer", "kaputt"])
async def test_token_exchange_rejects_missing_or_malformed_subject_token(
    subject_token: str | None,
) -> None:
    """Fehlendes, leeres oder nicht als JWT lesbares Subjekt-Token ergibt 401."""
    async with _client(_app()) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(subject_token))

    _assert_error(response, 401, "invalid_token")


async def test_token_exchange_rejects_expired_subject_token() -> None:
    """Ein abgelaufenes Subjekt-Token wird abgewiesen."""
    issuer = _issuer(ttl_seconds=-60)
    token = _subject_token(issuer)

    async with _client(_app(issuer)) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(token))

    _assert_error(response, 401, "invalid_token")
    assert token not in response.text


async def test_token_exchange_rejects_subject_token_from_foreign_issuer() -> None:
    """Ein Token eines fremden Ausstellers wird abgewiesen."""
    token = _subject_token(_issuer(issuer=_OTHER_ISSUER))

    async with _client(_app()) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(token))

    _assert_error(response, 401, "invalid_token")
    assert token not in response.text


async def test_token_exchange_rejects_subject_token_for_other_audience() -> None:
    """Ein gültiges calcops-Token ist kein zulässiges Subjekt für den Tausch."""
    issuer = _issuer()
    token = _subject_token(issuer, audience=_CALCOPS)

    async with _client(_app(issuer)) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(token))

    _assert_error(response, 401, "invalid_token")
    assert token not in response.text


@pytest.mark.parametrize("typ", ["JWT", "id+jwt"], ids=["jwt", "id-jwt"])
async def test_token_exchange_rejects_id_token_type(
    monkeypatch: pytest.MonkeyPatch,
    typ: str,
) -> None:
    """Nur ``typ=at+jwt`` wird als Subjekt-Token akzeptiert."""
    issuer = _issuer()
    monkeypatch.setattr(tokens_module, "_ACCESS_TOKEN_TYPE", typ)
    token = _subject_token(issuer)

    async with _client(_app(issuer)) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(token))

    _assert_error(response, 401, "invalid_token")
    assert token not in response.text


# ---------------------------------------------------------------------------
# Fehlerhafte Parameter: 400 mit spezifischem Fehlercode
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("grant_type", ["client_credentials", "authorization_code"])
async def test_token_exchange_rejects_unsupported_grant_type(grant_type: str) -> None:
    """Ein anderer Grant-Typ ergibt 400 unsupported_grant_type."""
    issuer = _issuer()
    token = _subject_token(issuer)

    async with _client(_app(issuer)) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(token, grant_type=grant_type))

    _assert_error(response, 400, "unsupported_grant_type")


@pytest.mark.parametrize(
    "subject_token_type",
    ["urn:ietf:params:oauth:token-type:jwt", "access_token"],
)
async def test_token_exchange_rejects_wrong_subject_token_type(subject_token_type: str) -> None:
    """Nur der Access-Token-Typ ist für ``subject_token_type`` erlaubt."""
    issuer = _issuer()
    token = _subject_token(issuer)

    async with _client(_app(issuer)) as client:
        response = await client.post(
            _EXCHANGE_PATH,
            data=_form(token, subject_token_type=subject_token_type),
        )

    _assert_error(response, 400, "invalid_request")


@pytest.mark.parametrize(
    "audience",
    [None, _BACKEND, "otlp-collector"],
    ids=["fehlt", "backend", "otlp-collector"],
)
async def test_token_exchange_rejects_unknown_or_missing_audience(
    audience: str | None,
) -> None:
    """Nur ``audience=calcops`` ist ein gültiges Ziel."""
    issuer = _issuer()
    token = _subject_token(issuer)

    async with _client(_app(issuer)) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(token, audience=audience))

    _assert_error(response, 400, "invalid_target")


@pytest.mark.parametrize("scope", ["read", "admin", "invoke admin"])
async def test_token_exchange_rejects_unsupported_scope(scope: str) -> None:
    """Außer ``invoke`` wird kein Scope vergeben."""
    issuer = _issuer()
    token = _subject_token(issuer)

    async with _client(_app(issuer)) as client:
        response = await client.post(_EXCHANGE_PATH, data=_form(token, scope=scope))

    _assert_error(response, 400, "invalid_scope")


# ---------------------------------------------------------------------------
# Größenlimit des Request-Bodys
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("padding", "expected_status"),
    [(16, 200), (1024 * 1024, 413)],
    ids=["normaler-body", "uebergrosser-body"],
)
async def test_token_exchange_enforces_body_size_limit(padding: int, expected_status: int) -> None:
    """Ein übergroßer Body wird mit 413 abgewiesen, ein normaler bleibt beim alten Status."""
    issuer = _issuer()
    app = _app(issuer)
    subject_token = _subject_token(issuer)
    data = {**_form(subject_token), "padding": "x" * padding}

    async with _client(app) as client:
        response = await client.post(_EXCHANGE_PATH, data=data)

    assert response.status_code == expected_status, response.text


# ---------------------------------------------------------------------------
# Keine Geheimnis-Leaks in Fehlerantworten
# ---------------------------------------------------------------------------


async def test_token_exchange_error_responses_do_not_leak_credentials() -> None:
    """Fehlerantworten enthalten weder Subjekt-Token noch Client-Secret."""
    issuer = _issuer()
    subject_token = _subject_token(issuer)
    expired_token = _subject_token(_issuer(ttl_seconds=-60))

    async with _client(_app(issuer)) as client:
        bad_scope = await client.post(
            _EXCHANGE_PATH,
            data={**_form(subject_token, scope="admin"), "client_secret": _client_credential},
        )
        expired = await client.post(_EXCHANGE_PATH, data=_form(expired_token))

    assert bad_scope.status_code == 400, bad_scope.text
    assert expired.status_code == 401, expired.text
    for response in (bad_scope, expired):
        assert subject_token not in response.text
        assert expired_token not in response.text
        assert _client_credential not in response.text
