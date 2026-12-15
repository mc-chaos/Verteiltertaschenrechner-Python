#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_auth_api.py
# Testing: pytest tests/unit/test_frontend_auth_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für Login, Session und Logout der Frontend-Browser-API.

Die Tests injizieren Fakes für Nutzer-Repository und Session-Store in
``create_frontend_app``; es gibt keinen echten Datenbank- oder Netzwerkzugriff.
"""

from __future__ import annotations

import hmac
from collections.abc import Sequence
from functools import cache
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.config import FrontendSettings

_SESSION_COOKIE = "calc_session"
_CSRF_COOKIE = "calc_csrf"
_LOGIN_FAILED = "Anmeldung fehlgeschlagen."


def _settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und Instrumentierung."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
    )


def _make_app(
    user_repository: FakeUserRepository,
    session_store: FakeSessionStore,
) -> FastAPI:
    """Baut eine App mit injizierten Auth-Fakes."""
    return create_frontend_app(
        settings=_settings(),
        user_repository=user_repository,
        session_store=session_store,
    )


def _client(app: FastAPI) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client ohne echten Netzwerk-Socket."""
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def _user_record(
    *,
    user_id: int = 7,
    username: str = "ada",
    role: str = "admin",
    password_hash: str = "",
    disabled: bool = False,
) -> Any:
    """Erzeugt einen ``UserRecord`` über das noch zu implementierende Modul."""
    from services.frontend.auth.users import UserRecord

    return UserRecord(
        user_id=user_id,
        username=username,
        role=role,
        password_hash=password_hash,
        disabled=disabled,
    )


@cache
def _hash_password(password: str) -> str:
    """Hasht ein Testpasswort mit der produktiven Passwort-Funktion."""
    from services.frontend.auth import passwords

    return passwords.hash_password(password)


def _identity(
    *,
    user_id: int = 7,
    role: str = "admin",
    csrf_secret: str = "csrf-secret",
) -> SessionIdentity:
    """Erzeugt eine geprüfte Session-Identität."""
    return SessionIdentity(user_id=user_id, role=role, csrf_secret=csrf_secret)


def _set_cookie_headers(response: httpx.Response) -> list[str]:
    """Liefert alle ``Set-Cookie``-Header einer Antwort."""
    return response.headers.get_list("set-cookie")


def _cookie_header(response: httpx.Response, name: str) -> str:
    """Liefert genau den ``Set-Cookie``-Header für einen Cookie-Namen."""
    matches = [
        header
        for header in _set_cookie_headers(response)
        if header.split("=", 1)[0].strip() == name
    ]
    assert len(matches) == 1, f"Erwartet genau ein Set-Cookie für {name}: {matches}"
    return matches[0]


class FakeUserRepository:
    """Ersatz für ``UserRepository`` mit aufgezeichneten Zugriffen."""

    def __init__(self, users: Sequence[Any] | None = None) -> None:
        """Indiziert die Nutzer nach Name und ID."""
        entries = list(users or [])
        self._by_name = {user.username: user for user in entries}
        self._by_id = {user.user_id: user for user in entries}
        self.username_calls: list[str] = []
        self.id_calls: list[int] = []

    async def get_by_username(self, username: str) -> Any:
        """Zeichnet den Suchnamen auf und liefert den Nutzer oder ``None``."""
        self.username_calls.append(username)
        return self._by_name.get(username)

    async def get_by_id(self, user_id: int) -> Any:
        """Zeichnet die ID auf und liefert den Nutzer oder ``None``."""
        self.id_calls.append(user_id)
        return self._by_id.get(user_id)


class FakeSessionStore:
    """Ersatz für ``SessionStore`` mit aufgezeichneten Aufrufen."""

    def __init__(
        self,
        identity: SessionIdentity | None = None,
        *,
        create_result: tuple[str, str] = ("raw-session", "csrf-secret"),
    ) -> None:
        """Speichert die Session-Antwort und das Ergebnis von ``create``."""
        self.identity = identity
        self.create_result = create_result
        self.created: list[tuple[int, str]] = []
        self.get_calls: list[str] = []
        self.deleted: list[str] = []
        self.deleted_users: list[int] = []
        self.csrf_checks: list[tuple[str | None, str]] = []

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Zeichnet die Erzeugung auf und liefert ID sowie CSRF-Secret."""
        self.created.append((user_id, role))
        return self.create_result

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Zeichnet den Cookie-Wert auf und liefert die vorbereitete Identität."""
        self.get_calls.append(raw_id)
        return self.identity

    async def delete(self, raw_id: str) -> None:
        """Zeichnet das Löschen einer Session auf."""
        self.deleted.append(raw_id)

    async def delete_for_user(self, user_id: int) -> None:
        """Zeichnet das Löschen aller Sessions eines Nutzers auf."""
        self.deleted_users.append(user_id)

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Prüft den Header zeitkonstant gegen das CSRF-Secret der Session."""
        self.csrf_checks.append((header_value, session.csrf_secret))
        if header_value is None:
            return False
        return hmac.compare_digest(header_value, session.csrf_secret)


# ---------------------------------------------------------------------------
# POST /api/login
# ---------------------------------------------------------------------------


async def test_login_sets_session_and_csrf_cookies_for_valid_credentials() -> None:
    """Gültige Credentials liefern 200, Nutzerdaten und beide Cookies."""
    user = _user_record(
        user_id=7, username="ada", role="admin", password_hash=_hash_password("geheim123")
    )
    repository = FakeUserRepository([user])
    store = FakeSessionStore(create_result=("raw-session", "csrf-secret"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post(
            "/api/login",
            json={"username": "ada", "password": "geheim123"},
        )

    assert response.status_code == 200
    assert response.json() == {"user": {"name": "ada", "role": "admin"}}
    assert store.created == [(7, "admin")]

    session_cookie = _cookie_header(response, _SESSION_COOKIE).lower()
    csrf_cookie = _cookie_header(response, _CSRF_COOKIE).lower()
    assert "raw-session" in session_cookie
    assert "httponly" in session_cookie
    assert "samesite=lax" in session_cookie
    assert "path=/" in session_cookie
    assert "csrf-secret" in csrf_cookie
    assert "httponly" not in csrf_cookie
    assert "samesite=lax" in csrf_cookie
    assert "path=/" in csrf_cookie


async def test_login_rejects_unknown_wrong_and_disabled_uniformly() -> None:
    """Unbekannter Nutzer, falsches Passwort und deaktivierter Nutzer sind ununterscheidbar."""
    repository = FakeUserRepository(
        [
            _user_record(user_id=1, username="ada", password_hash=_hash_password("geheim123")),
            _user_record(user_id=2, username="bob", password_hash=_hash_password("anderes")),
            _user_record(
                user_id=3,
                username="carol",
                password_hash=_hash_password("geheim123"),
                disabled=True,
            ),
        ]
    )
    store = FakeSessionStore()
    app = _make_app(repository, store)

    async with _client(app) as client:
        unknown = await client.post(
            "/api/login",
            json={"username": "zoe", "password": "geheim123"},
        )
        wrong = await client.post(
            "/api/login",
            json={"username": "bob", "password": "geheim123"},
        )
        disabled = await client.post(
            "/api/login",
            json={"username": "carol", "password": "geheim123"},
        )

    for response in (unknown, wrong, disabled):
        assert response.status_code == 401
        assert _set_cookie_headers(response) == []
    assert unknown.json() == wrong.json() == disabled.json()
    assert _LOGIN_FAILED in str(unknown.json())
    auth_headers = {
        response.headers.get("www-authenticate") for response in (unknown, wrong, disabled)
    }
    assert len(auth_headers) == 1
    assert None not in auth_headers
    assert store.created == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"username": "ada"},
        {"password": "geheim123"},
        {"username": "ada", "password": "geheim123", "remember": True},
    ],
)
async def test_login_rejects_invalid_body_with_422(payload: dict[str, object]) -> None:
    """Fehlende Felder und unbekannte Felder werden mit 422 abgewiesen."""
    repository = FakeUserRepository([_user_record(password_hash=_hash_password("geheim123"))])
    store = FakeSessionStore()
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post("/api/login", json=payload)

    assert response.status_code == 422
    assert _set_cookie_headers(response) == []
    assert store.created == []


# ---------------------------------------------------------------------------
# GET /api/session
# ---------------------------------------------------------------------------


async def test_session_returns_current_identity() -> None:
    """Eine gültige Session liefert Name und Rolle aus dem Nutzer-Datensatz."""
    repository = FakeUserRepository([_user_record(user_id=7, username="ada", role="admin")])
    store = FakeSessionStore(identity=_identity(user_id=7, role="admin"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.get("/api/session", cookies={_SESSION_COOKIE: "raw-session"})

    assert response.status_code == 200
    assert response.json() == {"user": {"name": "ada", "role": "admin"}}
    assert store.get_calls == ["raw-session"]
    assert repository.id_calls == [7]
    assert store.deleted == []


async def test_session_without_cookie_is_unauthorized() -> None:
    """Ohne Session-Cookie antwortet der Endpunkt mit 401 und ``WWW-Authenticate``."""
    repository = FakeUserRepository()
    store = FakeSessionStore(identity=None)
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.get("/api/session")

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert repository.id_calls == []


async def test_session_with_expired_cookie_is_unauthorized() -> None:
    """Eine abgelaufene Session liefert 401, auch wenn das Cookie noch gesendet wird."""
    repository = FakeUserRepository()
    store = FakeSessionStore(identity=None)
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.get("/api/session", cookies={_SESSION_COOKIE: "raw-session"})

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert store.get_calls == ["raw-session"]


async def test_session_of_disabled_user_is_rejected_and_deleted() -> None:
    """Ein zwischenzeitlich deaktivierter Nutzer verliert die Session mit 401."""
    repository = FakeUserRepository([_user_record(user_id=7, username="ada", disabled=True)])
    store = FakeSessionStore(identity=_identity(user_id=7))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.get("/api/session", cookies={_SESSION_COOKIE: "raw-session"})

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert store.deleted == ["raw-session"]


async def test_session_of_deleted_user_is_rejected_and_deleted() -> None:
    """Ein gelöschter Nutzer verliert die Session mit 401."""
    repository = FakeUserRepository()
    store = FakeSessionStore(identity=_identity(user_id=7))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.get("/api/session", cookies={_SESSION_COOKIE: "raw-session"})

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert store.deleted == ["raw-session"]


# ---------------------------------------------------------------------------
# POST /api/logout
# ---------------------------------------------------------------------------


async def test_logout_without_session_is_unauthorized() -> None:
    """Ohne gültige Session antwortet Logout mit 401."""
    repository = FakeUserRepository()
    store = FakeSessionStore(identity=None)
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post("/api/logout")

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert store.deleted == []


@pytest.mark.parametrize("header_value", [None, "", "csrf-ab", "csrf-secret ", "falsch"])
async def test_logout_with_missing_or_wrong_csrf_is_forbidden(
    header_value: str | None,
) -> None:
    """Fehlender oder falscher ``X-CSRF-Token`` ergibt 403 ohne Löschung."""
    repository = FakeUserRepository([_user_record(user_id=7)])
    store = FakeSessionStore(identity=_identity(user_id=7, csrf_secret="csrf-secret"))
    app = _make_app(repository, store)
    headers = {} if header_value is None else {"X-CSRF-Token": header_value}

    async with _client(app) as client:
        response = await client.post(
            "/api/logout",
            headers=headers,
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 403
    assert store.deleted == []
    assert store.csrf_checks == [(header_value, "csrf-secret")]


async def test_logout_with_valid_csrf_deletes_session_and_cookies() -> None:
    """Mit gültigem CSRF-Token antwortet Logout mit 204 und räumt Session und Cookies ab."""
    repository = FakeUserRepository([_user_record(user_id=7)])
    store = FakeSessionStore(identity=_identity(user_id=7, csrf_secret="csrf-secret"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post(
            "/api/logout",
            headers={"X-CSRF-Token": "csrf-secret"},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 204
    assert store.deleted == ["raw-session"]
    for name in (_SESSION_COOKIE, _CSRF_COOKIE):
        header = _cookie_header(response, name).lower()
        assert "max-age=0" in header or "1970" in header
