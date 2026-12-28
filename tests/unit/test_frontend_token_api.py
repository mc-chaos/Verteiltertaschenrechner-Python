#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_token_api.py
# Testing: pytest tests/unit/test_frontend_token_api.py
# Frameworks: ruff, pytest, fastapi, httpx, pyjwt

"""Unit-Tests für die Token-Endpunkte und Health der Frontend-App (TASK-60).

Geprüft werden JWKS, OIDC-Discovery, das Workload-Token-Minting per
Client-Credentials (inklusive Secret-Rotation, Fehlerhüllen und Body-Limit),
der RFC-8693-Token-Exchange (Claims, Fehlercodes, Rate-Limit pro sub) sowie
create_frontend_app mit injizierten Fakes (healthz, api/health, Routen).
Der HTTP-Verkehr läuft über ASGITransport ohne Netz.
"""

from __future__ import annotations

from typing import Final, cast

import httpx
import jwt
import pytest
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import UserRecord
from services.frontend.auth_api import (
    ACCESS_TOKEN_TYPE_URI,
    MAX_AUTH_BODY_BYTES,
    TOKEN_EXCHANGE_GRANT,
    WORKLOAD_GRANT,
)
from services.frontend.config import FrontendSettings

CID: Final[str] = "otlp-client"
PW: Final[str] = "pw"
ALT: Final[str] = "alt"
_ISSUER: Final[TokenIssuer] = TokenIssuer()
ERWARTETE_ROUTEN: Final[set[str]] = {
    "/api/login",
    "/api/logout",
    "/api/session",
    "/api/admin/users",
    "/api/admin/users/{user_id}",
    "/auth/jwks",
    "/auth/workload-token",
    "/auth/token-exchange",
    "/.well-known/openid-configuration",
    "/healthz",
    "/api/health",
}


class FakeLeereNutzer:
    """Benanntes Lese-Repository ohne Konten."""

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Es gibt keine Nutzer."""
        return None

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Es gibt keine Nutzer."""
        return None


class FakeLeereAdmin:
    """Benanntes Admin-Repository ohne Konten."""

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Es wird nichts angelegt."""
        return None

    async def list_all(self) -> list[UserRecord]:
        """Es gibt keine Nutzer."""
        return []

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Es gibt nichts zu ändern."""
        return None

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """Es gibt nichts zu löschen."""
        return False


class FakeLeererTresor:
    """Benannter Session-Store ohne Sessions."""

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Im Token-API-Test nicht genutzt."""
        raise AssertionError("create darf hier nicht aufgerufen werden.")

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Es gibt keine Sessions."""
        return None

    async def delete(self, raw_id: str) -> None:
        """Es gibt nichts zu löschen."""

    async def delete_for_user(self, user_id: int, *, conn: object | None = None) -> None:
        """Es gibt nichts zu löschen."""

    async def purge_expired(self) -> None:
        """Es gibt nichts aufzuräumen."""

    async def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Ohne Sessions gibt es kein gültiges CSRF."""
        return False


class FakeZustandsPruefer:
    """Benannte Health-Probe mit einstellbarem Zustand und Fehler."""

    def __init__(self, gesund: bool = True, fehler: Exception | None = None) -> None:
        """Initialisiert die Probe mit Zustand und optionalem Fehler."""
        self._gesund = gesund
        self._fehler = fehler

    async def is_healthy(self) -> bool:
        """Liefert den Zustand oder wirft den konfigurierten Fehler."""
        if self._fehler is not None:
            raise self._fehler
        return self._gesund


def _baue_app(
    settings: FrontendSettings | None = None, probe: FakeZustandsPruefer | None = None
) -> FastAPI:
    """Baut die App mit injizierten Fakes und dem echten Token-Aussteller."""
    return create_frontend_app(
        settings=settings or FrontendSettings(otlp_client_id=CID, otlp_client_secret=PW),
        user_repository=FakeLeereNutzer(),
        admin_repository=FakeLeereAdmin(),
        session_store=FakeLeererTresor(),
        token_issuer=_ISSUER,
        health_probe=probe or FakeZustandsPruefer(),
    )


def _client(app: FastAPI) -> httpx.AsyncClient:
    """Baut einen netzfreien ASGI-Client für die App."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


def _workload_form(geheim: str = PW, grant: str = WORKLOAD_GRANT) -> dict[str, str]:
    """Baut den Client-Credentials-Formbody für das Workload-Minting."""
    return {"grant_type": grant, "client_id": CID, "client_secret": geheim}


def _subjekt_jwt(subject: str = "7") -> str:
    """Stellt ein gültiges Backend-Subjekt-Token für den Exchange aus."""
    return _ISSUER.issue(subject=subject, name="user1", role="user", audience="backend")


def _exchange_form(
    jwt_value: str, audience: str = "calcops", scope: str = "invoke"
) -> dict[str, str]:
    """Baut den RFC-8693-Formbody für den Token-Exchange."""
    return {
        "grant_type": TOKEN_EXCHANGE_GRANT,
        "subject_token": jwt_value,
        "subject_token_type": ACCESS_TOKEN_TYPE_URI,
        "audience": audience,
        "scope": scope,
    }


def _pruefe_no_store(antwort: httpx.Response) -> None:
    """Token-Antworten (auch Fehler) verbieten das Caching."""
    assert antwort.headers["cache-control"] == "no-store"
    assert antwort.headers["pragma"] == "no-cache"


def _claims_von(jwt_value: str) -> dict[str, object]:
    """Dekodiert die Claims ohne Signaturprüfung für Strukturassertionen."""
    return cast("dict[str, object]", jwt.decode(jwt_value, options={"verify_signature": False}))


async def test_jwks_endpunkt_oeffentlicher_schluessel() -> None:
    """GET /auth/jwks liefert genau einen öffentlichen Schlüssel ohne Geheimfelder."""
    async with _client(_baue_app()) as client:
        antwort = await client.get("/auth/jwks")
    assert antwort.status_code == 200
    body = cast("dict[str, object]", antwort.json())
    schluessel = cast("list[dict[str, object]]", body["keys"])
    assert len(schluessel) == 1
    jwk = schluessel[0]
    assert jwk["kty"] == "RSA"
    assert jwk["use"] == "sig"
    assert jwk["alg"] == "RS256"
    assert jwk["kid"] == _ISSUER.kid
    for feld in ("d", "p", "q", "dp", "dq", "qi"):
        assert feld not in jwk


async def test_oidc_discovery_felder() -> None:
    """Die Discovery nennt Issuer, JWKS, Token-Endpunkt, Grants und RS256."""
    async with _client(_baue_app()) as client:
        antwort = await client.get("/.well-known/openid-configuration")
    assert antwort.status_code == 200
    body = cast("dict[str, object]", antwort.json())
    issuer = "http://frontend:8000"
    assert body["issuer"] == issuer
    assert body["jwks_uri"] == f"{issuer}/auth/jwks"
    assert body["token_endpoint"] == f"{issuer}/auth/workload-token"
    grants = cast("list[str]", body["grant_types_supported"])
    assert WORKLOAD_GRANT in grants
    assert TOKEN_EXCHANGE_GRANT in grants
    assert "RS256" in cast("list[str]", body["id_token_signing_alg_values_supported"])


async def test_workload_token_erfolg() -> None:
    """Korrekte Credentials minten ein RS256-Token für den OTLP-Collector."""
    async with _client(_baue_app()) as client:
        antwort = await client.post("/auth/workload-token", data=_workload_form())
    assert antwort.status_code == 200
    _pruefe_no_store(antwort)
    body = cast("dict[str, object]", antwort.json())
    assert body["expires_in"] == 60
    assert body["token_type"] == "Bearer"
    raw_jwt = cast(str, body["access_token"])
    claims = _claims_von(raw_jwt)
    assert claims["aud"] == "otlp-collector"
    assert claims["scope"] == "otlp.export"
    assert claims["sub"] == CID
    assert claims["name"] == CID
    assert claims["role"] == "service"
    assert claims["typ"] == "at+jwt"
    assert _ISSUER.verify_access_token(raw_jwt, audience="otlp-collector")["sub"] == CID


async def test_workload_token_previous_secret_akzeptiert() -> None:
    """Während der Rotation gilt auch das vorherige Client-Secret."""
    settings = FrontendSettings(
        otlp_client_id=CID, otlp_client_secret=PW, otlp_client_secret_previous=ALT
    )
    async with _client(_baue_app(settings)) as client:
        antwort = await client.post("/auth/workload-token", data=_workload_form(geheim=ALT))
    assert antwort.status_code == 200


async def test_workload_token_leeres_previous_ignoriert() -> None:
    """Ein leeres Previous-Secret akzeptiert keine leere Anmeldung."""
    settings = FrontendSettings(
        otlp_client_id=CID, otlp_client_secret=PW, otlp_client_secret_previous=""
    )
    async with _client(_baue_app(settings)) as client:
        antwort = await client.post("/auth/workload-token", data=_workload_form(geheim=""))
    assert antwort.status_code == 401
    assert cast("dict[str, object]", antwort.json())["error"] == "invalid_client"


async def test_workload_token_falsche_credentials_401() -> None:
    """Falsche Credentials liefern invalid_client mit deutscher Meldung und Bearer."""
    async with _client(_baue_app()) as client:
        antwort = await client.post("/auth/workload-token", data=_workload_form(geheim="falsch"))
    assert antwort.status_code == 401
    body = cast("dict[str, object]", antwort.json())
    assert body["error"] == "invalid_client"
    assert body["error_description"] == "Client-Anmeldung fehlgeschlagen."
    assert antwort.headers["www-authenticate"] == "Bearer"
    _pruefe_no_store(antwort)


async def test_workload_token_nicht_ascii_secret_401() -> None:
    """F4b: Nicht-ASCII im Client-Secret liefert 401 invalid_client statt 500."""
    async with _client(_baue_app()) as client:
        antwort = await client.post("/auth/workload-token", data=_workload_form(geheim="ä"))
    assert antwort.status_code == 401
    body = cast("dict[str, object]", antwort.json())
    assert body["error"] == "invalid_client"
    assert antwort.headers["www-authenticate"] == "Bearer"
    _pruefe_no_store(antwort)


async def test_workload_token_nicht_konfiguriert_503() -> None:
    """Ohne OTLP-Konfiguration antwortet der Endpunkt mit temporarily_unavailable."""
    async with _client(_baue_app(FrontendSettings())) as client:
        antwort = await client.post("/auth/workload-token", data=_workload_form())
    assert antwort.status_code == 503
    body = cast("dict[str, object]", antwort.json())
    assert body["error"] == "temporarily_unavailable"
    beschreibung = body["error_description"]
    assert isinstance(beschreibung, str)
    assert len(beschreibung) > 0
    _pruefe_no_store(antwort)


async def test_workload_token_falscher_grant_type_400() -> None:
    """Ein falscher grant_type liefert invalid_request."""
    async with _client(_baue_app()) as client:
        antwort = await client.post(
            "/auth/workload-token", data=_workload_form(grant="authorization_code")
        )
    assert antwort.status_code == 400
    assert cast("dict[str, object]", antwort.json())["error"] == "invalid_request"


async def test_workload_token_body_limit_413() -> None:
    """Ein Body über MAX_AUTH_BODY_BYTES wird abgewiesen."""
    async with _client(_baue_app()) as client:
        antwort = await client.post(
            "/auth/workload-token",
            content=b"x" * (MAX_AUTH_BODY_BYTES + 1),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    assert antwort.status_code == 413


async def test_token_exchange_erfolg() -> None:
    """Der Exchange verengt das Backend-Token auf aud=calcops mit scope=invoke."""
    async with _client(_baue_app()) as client:
        antwort = await client.post("/auth/token-exchange", data=_exchange_form(_subjekt_jwt()))
    assert antwort.status_code == 200
    _pruefe_no_store(antwort)
    body = cast("dict[str, object]", antwort.json())
    assert body["issued_token_type"] == ACCESS_TOKEN_TYPE_URI
    assert body["token_type"] == "Bearer"
    assert body["expires_in"] == 60
    assert body["scope"] == "invoke"
    claims = _claims_von(cast(str, body["access_token"]))
    assert claims["aud"] == "calcops"
    assert claims["scope"] == "invoke"
    assert claims["typ"] == "at+jwt"
    assert claims["sub"] == "7"
    assert claims["name"] == "user1"
    assert claims["role"] == "user"


@pytest.mark.parametrize(
    ("feld", "wert", "fehler"),
    [
        ("grant_type", WORKLOAD_GRANT, "unsupported_grant_type"),
        ("subject_token_type", "urn:falsch", "invalid_request"),
        ("audience", "backend", "invalid_target"),
        ("scope", "fremd", "invalid_scope"),
    ],
    ids=["grant", "token-typ", "audience", "scope"],
)
async def test_token_exchange_fehler_400(feld: str, wert: str, fehler: str) -> None:
    """Ungültige Exchange-Parameter liefern die jeweiligen OAuth-Fehlercodes."""
    form = _exchange_form(_subjekt_jwt())
    form[feld] = wert
    async with _client(_baue_app()) as client:
        antwort = await client.post("/auth/token-exchange", data=form)
    assert antwort.status_code == 400
    assert cast("dict[str, object]", antwort.json())["error"] == fehler
    _pruefe_no_store(antwort)


async def test_token_exchange_ohne_subject_token_400() -> None:
    """Ohne subject_token liefert der Exchange invalid_request."""
    form = _exchange_form(_subjekt_jwt())
    del form["subject_token"]
    async with _client(_baue_app()) as client:
        antwort = await client.post("/auth/token-exchange", data=form)
    assert antwort.status_code == 400
    assert cast("dict[str, object]", antwort.json())["error"] == "invalid_request"


@pytest.mark.parametrize("modus", ["kaputt", "fremde-audience"], ids=["kaputt", "aud"])
async def test_token_exchange_ungueltiges_subjekt_token_401(modus: str) -> None:
    """Ein ungültiges Subjekt-Token liefert invalid_token."""
    jwt_value = (
        "kein.jwt"
        if modus == "kaputt"
        else _ISSUER.issue(subject="7", name="user1", role="user", audience="calcops")
    )
    async with _client(_baue_app()) as client:
        antwort = await client.post("/auth/token-exchange", data=_exchange_form(jwt_value))
    assert antwort.status_code == 401
    assert cast("dict[str, object]", antwort.json())["error"] == "invalid_token"
    _pruefe_no_store(antwort)


async def test_token_exchange_rate_limit_pro_sub() -> None:
    """Nach 30 Mints je sub folgt 429; ein anderer sub bleibt frei."""
    form = _exchange_form(_subjekt_jwt())
    async with _client(_baue_app()) as client:
        for _ in range(30):
            assert (await client.post("/auth/token-exchange", data=form)).status_code == 200
        antwort = await client.post("/auth/token-exchange", data=form)
        assert antwort.status_code == 429
        assert cast("dict[str, object]", antwort.json())["error"] == "temporarily_unavailable"
        assert 1 <= int(antwort.headers["retry-after"]) <= 60
        andere = _exchange_form(_subjekt_jwt(subject="8"))
        assert (await client.post("/auth/token-exchange", data=andere)).status_code == 200


async def test_healthz_immer_200() -> None:
    """GET /healthz antwortet immer mit 200 und ok."""
    async with _client(_baue_app()) as client:
        antwort = await client.get("/healthz")
    assert antwort.status_code == 200
    assert antwort.json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("gesund", "fehler", "status", "zustand"),
    [
        (True, None, 200, "ok"),
        (False, None, 503, "degraded"),
        (True, RuntimeError("DB nicht erreichbar."), 503, "degraded"),
    ],
    ids=["gesund", "degraded", "probe-fehler"],
)
async def test_api_health_zustand(
    gesund: bool, fehler: Exception | None, status: int, zustand: str
) -> None:
    """GET /api/health meldet ok/degraded über die injizierte Health-Probe."""
    app = _baue_app(probe=FakeZustandsPruefer(gesund=gesund, fehler=fehler))
    async with _client(app) as client:
        antwort = await client.get("/api/health")
    assert antwort.status_code == status
    assert cast("dict[str, object]", antwort.json())["status"] == zustand


def test_create_frontend_app_routen_vorhanden() -> None:
    """Die App registriert alle Auth-, Token- und Health-Routen."""
    app = _baue_app()
    schema = cast("dict[str, object]", app.openapi())
    pfade = set(cast("dict[str, object]", schema["paths"]))
    assert pfade >= ERWARTETE_ROUTEN
