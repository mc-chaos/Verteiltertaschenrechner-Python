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
import time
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
_CLIENT_HOST = "client-a"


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
    login_rate_limiter: FakeLoginRateLimiter | None = None,
) -> FastAPI:
    """Baut eine App mit injizierten Auth-Fakes.

    Ein Login-Limiter wird nur übergeben, wenn der Test ihn kontrolliert; sonst
    bindet die Laufzeit ihn lazy.
    """
    extra: dict[str, Any] = {}
    if login_rate_limiter is not None:
        extra["login_rate_limiter"] = login_rate_limiter
    return create_frontend_app(
        settings=_settings(),
        user_repository=user_repository,
        session_store=session_store,
        **extra,
    )


def _client(app: FastAPI, *, host: str = _CLIENT_HOST) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client ohne echten Netzwerk-Socket."""
    transport = httpx.ASGITransport(app=app, client=(host, 12345))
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


def _cookie_attributes(header: str) -> set[str]:
    """Liefert die Attributnamen eines ``Set-Cookie``-Headers in Kleinschreibung."""
    return {
        attribute.split("=", 1)[0].strip().lower()
        for attribute in header.split(";")[1:]
        if attribute.strip()
    }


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
        """Zeichnet den Cookie-Wert auf und liefert die vorbereitete Identität.

        Eine bereits gelöschte Session gilt als ungültig; so wird ein Replay des
        alten Cookies nach dem Logout realistisch abgewiesen.
        """
        self.get_calls.append(raw_id)
        if raw_id in self.deleted:
            return None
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


class FakeLoginRateLimiter:
    """Ersatz für den Login-Limiter mit aufgezeichneten Aufrufen."""

    def __init__(self, retry_after: int | None = None) -> None:
        """Speichert die Limiter-Antwort und initialisiert das Aufrufprotokoll."""
        self.retry_after = retry_after
        self.allow_calls: list[str] = []
        self.reset_calls: list[str] = []

    def allow(self, key: str) -> int | None:
        """Zeichnet den Schlüssel auf und liefert ``None`` oder Retry-After."""
        self.allow_calls.append(key)
        return self.retry_after

    def reset(self, key: str) -> None:
        """Zeichnet das Zurücksetzen eines Schlüssels auf."""
        self.reset_calls.append(key)


class FakeClock:
    """Steuerbare Uhr in Sekunden für deterministische Fenstertests."""

    def __init__(self, now: float = 1000.0) -> None:
        """Startet die Uhr bei einem festen Zeitpunkt."""
        self.now = now

    def __call__(self) -> float:
        """Liefert die aktuelle Fake-Zeit."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Verschiebt die Uhr um die angegebenen Sekunden."""
        self.now += seconds


def _login_rate_limiter(
    *,
    max_attempts: int = 5,
    window_seconds: float = 60.0,
    clock: FakeClock,
) -> Any:
    """Erzeugt den realen Login-Limiter über das noch zu implementierende Modul."""
    from services.frontend.app import LoginRateLimiter

    return LoginRateLimiter(
        max_attempts=max_attempts,
        window_seconds=window_seconds,
        clock=clock,
    )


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
    app = _make_app(repository, store, FakeLoginRateLimiter())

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


async def test_login_sets_secure_cookies_for_forwarded_https() -> None:
    """``X-Forwarded-Proto: https`` des vertrauenswürdigen Proxys setzt ``Secure``.

    Hinter einer TLS-terminierenden Nginx ist das Request-Scheme ``http``; nur
    das Proxy-Signal zeigt, dass der Browser über HTTPS spricht.
    """
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    app = _make_app(FakeUserRepository([user]), FakeSessionStore(), FakeLoginRateLimiter())

    async with _client(app) as client:
        response = await client.post(
            "/api/login",
            headers={"X-Forwarded-Proto": "https"},
            json={"username": "ada", "password": "geheim123"},
        )

    assert response.status_code == 200
    for name in (_SESSION_COOKIE, _CSRF_COOKIE):
        attributes = _cookie_attributes(_cookie_header(response, name))
        assert "path" in attributes, f"Kein Cookie-Attribut geparst für {name}: {attributes}"
        assert "secure" in attributes, f"Secure fehlt für {name}: {attributes}"


@pytest.mark.parametrize("headers", [{}, {"X-Forwarded-Proto": "http"}])
async def test_login_cookies_stay_insecure_without_forwarded_https(
    headers: dict[str, str],
) -> None:
    """Ohne https-Signal bleibt ``Secure`` weg, damit lokales HTTP weiter funktioniert."""
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    app = _make_app(FakeUserRepository([user]), FakeSessionStore(), FakeLoginRateLimiter())

    async with _client(app) as client:
        response = await client.post(
            "/api/login",
            headers=headers,
            json={"username": "ada", "password": "geheim123"},
        )

    assert response.status_code == 200
    for name in (_SESSION_COOKIE, _CSRF_COOKIE):
        attributes = _cookie_attributes(_cookie_header(response, name))
        assert "path" in attributes, f"Kein Cookie-Attribut geparst für {name}: {attributes}"
        assert "secure" not in attributes, f"Secure unerwartet für {name}: {attributes}"
    assert "httponly" in _cookie_attributes(_cookie_header(response, _SESSION_COOKIE))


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
    app = _make_app(repository, store, FakeLoginRateLimiter())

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


async def test_login_unknown_user_runs_password_verification_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unbekannte Nutzer kosten genau eine Passwortprüfung wie bekannte.

    Ohne Dummy-Hash überspringt der Login bei unbekanntem Namen die teure
    Argon2-Verifikation; die Laufzeit verrät dann, ob der Name existiert.
    """
    import services.frontend.app as frontend_app

    real_verify = frontend_app.verify_password
    calls: list[tuple[str, str]] = []

    def recording_verify(password: str, stored: str) -> bool:
        """Zeichnet jede Verifikation auf und reicht sie an Argon2 weiter."""
        calls.append((password, stored))
        return real_verify(password, stored)

    monkeypatch.setattr(frontend_app, "verify_password", recording_verify)

    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    app = _make_app(FakeUserRepository([user]), FakeSessionStore(), FakeLoginRateLimiter())

    async with _client(app) as client:
        unknown = await client.post(
            "/api/login",
            json={"username": "zoe", "password": "geheim123"},
        )
        unknown_calls = list(calls)
        calls.clear()
        known = await client.post(
            "/api/login",
            json={"username": "ada", "password": "falsch"},
        )
        known_calls = list(calls)

    assert unknown.status_code == 401
    assert known.status_code == 401
    assert len(unknown_calls) == 1, (
        f"Unbekannter Nutzer verifizierte {len(unknown_calls)}x statt 1x"
    )
    assert len(known_calls) == 1, f"Bekannter Nutzer verifizierte {len(known_calls)}x statt 1x"
    assert unknown_calls[0][0] == "geheim123"
    # Nur ein echter Argon2id-Hash hat denselben Aufwand wie die reale Prüfung.
    assert unknown_calls[0][1].startswith("$argon2id$")


async def test_login_unknown_user_takes_comparable_time() -> None:
    """Unbekannte und bekannte Nutzer brauchen vergleichbar lange.

    Gemessen wird je drei Mal die schnellste Laufzeit, damit
    Scheduler-Ausschläge den Vergleich nicht verfälschen. Die Toleranz ist
    großzügig: sie belegt nur, dass keine Größenordnung fehlt.
    """
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    app = _make_app(FakeUserRepository([user]), FakeSessionStore(), FakeLoginRateLimiter())

    async def fastest(username: str) -> float:
        """Liefert die kürzeste gemessene Login-Dauer für einen Nutzernamen."""
        best = float("inf")
        async with _client(app) as client:
            for _ in range(3):
                started = time.perf_counter()
                response = await client.post(
                    "/api/login",
                    json={"username": username, "password": "falsch"},
                )
                best = min(best, time.perf_counter() - started)
                assert response.status_code == 401
        return best

    known = await fastest("ada")
    unknown = await fastest("zoe")

    assert unknown >= known * 0.5, (
        f"Unbekannter Nutzer war deutlich schneller ({unknown:.4f}s vs {known:.4f}s) - "
        "das Timing verrät die Existenz des Namens."
    )


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("admin' OR '1'='1", "x' OR '1'='1"),
        ("ada'; DROP TABLE users; --", "geheim123"),
    ],
)
async def test_login_rejects_sql_injection_like_credentials_uniformly(
    username: str,
    password: str,
) -> None:
    """SQL-Injection-artige Eingaben antworten wie unbekannte Zugangsdaten: 401 ohne Hinweis."""
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    repository = FakeUserRepository([user])
    store = FakeSessionStore()
    app = _make_app(repository, store, FakeLoginRateLimiter())

    async with _client(app) as client:
        injected = await client.post(
            "/api/login",
            json={"username": username, "password": password},
        )
        unknown = await client.post(
            "/api/login",
            json={"username": "zoe", "password": "geheim123"},
        )

    assert injected.status_code == 401
    assert _set_cookie_headers(injected) == []
    assert injected.json() == unknown.json()
    assert _LOGIN_FAILED in str(injected.json())
    assert store.created == []
    assert repository.username_calls == [username, "zoe"]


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
    limiter = FakeLoginRateLimiter(retry_after=99)
    app = _make_app(repository, store, limiter)

    async with _client(app) as client:
        response = await client.post("/api/login", json=payload)

    assert response.status_code == 422
    assert _set_cookie_headers(response) == []
    assert store.created == []
    assert limiter.allow_calls == []


async def test_login_returns_429_with_retry_after_when_limiter_denies() -> None:
    """Ein verweigernder Limiter blockiert den Login vor der Credential-Prüfung."""
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    repository = FakeUserRepository([user])
    store = FakeSessionStore()
    limiter = FakeLoginRateLimiter(retry_after=7)
    app = _make_app(repository, store, limiter)

    async with _client(app) as client:
        response = await client.post(
            "/api/login",
            json={"username": " Ada ", "password": "geheim123"},
        )

    assert response.status_code == 429
    retry_after = response.headers.get("retry-after")
    assert retry_after is not None
    assert int(retry_after) == 7
    assert _set_cookie_headers(response) == []
    assert store.created == []
    assert repository.username_calls == []
    assert limiter.allow_calls == [f"{_CLIENT_HOST}|ada"]
    assert limiter.reset_calls == []


async def test_login_429_does_not_reveal_whether_user_exists() -> None:
    """Geblockte Logins antworten für bekannte und unbekannte Nutzer identisch."""
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    repository = FakeUserRepository([user])
    limiter = FakeLoginRateLimiter(retry_after=3)
    app = _make_app(repository, FakeSessionStore(), limiter)

    async with _client(app) as client:
        known = await client.post("/api/login", json={"username": "ada", "password": "geheim123"})
        unknown = await client.post("/api/login", json={"username": "zoe", "password": "geheim123"})

    assert known.status_code == 429
    assert unknown.status_code == 429
    assert known.json() == unknown.json()
    assert repository.username_calls == []


async def test_login_success_resets_limiter() -> None:
    """Ein erfolgreicher Login setzt den Zähler des Schlüssels zurück."""
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    limiter = FakeLoginRateLimiter()
    app = _make_app(FakeUserRepository([user]), FakeSessionStore(), limiter)

    async with _client(app) as client:
        response = await client.post(
            "/api/login",
            json={"username": "ada", "password": "geheim123"},
        )

    assert response.status_code == 200
    assert limiter.allow_calls == [f"{_CLIENT_HOST}|ada"]
    assert limiter.reset_calls == [f"{_CLIENT_HOST}|ada"]


@pytest.mark.parametrize(
    ("sent", "normalized"),
    [
        (" Ada ", "ada"),
        ("BOB", "bob"),
    ],
)
async def test_login_limiter_key_uses_normalized_username(
    sent: str,
    normalized: str,
) -> None:
    """Der Limiter-Schlüssel verbindet Client-Adresse und normalisierten Namen."""
    limiter = FakeLoginRateLimiter()
    app = _make_app(FakeUserRepository(), FakeSessionStore(), limiter)

    async with _client(app) as client:
        response = await client.post(
            "/api/login",
            json={"username": sent, "password": "egal"},
        )

    assert response.status_code == 401
    assert limiter.allow_calls == [f"{_CLIENT_HOST}|{normalized}"]


async def test_login_failed_attempts_exhaust_limit() -> None:
    """Fehlgeschlagene Logins zählen; danach antwortet der Login mit 429."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=2, clock=clock)
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    app = _make_app(FakeUserRepository([user]), FakeSessionStore(), limiter)

    async with _client(app) as client:
        first = await client.post("/api/login", json={"username": "ada", "password": "falsch"})
        second = await client.post("/api/login", json={"username": "ada", "password": "falsch"})
        blocked = await client.post("/api/login", json={"username": "ada", "password": "falsch"})

    assert first.status_code == 401
    assert second.status_code == 401
    assert blocked.status_code == 429
    retry_after = blocked.headers.get("retry-after")
    assert retry_after is not None
    assert int(retry_after) >= 1


async def test_login_allowed_again_after_window_expires() -> None:
    """Nach Ablauf des festen Fensters ist ein neuer Versuch möglich."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=1, clock=clock)
    app = _make_app(FakeUserRepository(), FakeSessionStore(), limiter)

    async with _client(app) as client:
        first = await client.post("/api/login", json={"username": "ada", "password": "egal"})
        blocked = await client.post("/api/login", json={"username": "ada", "password": "egal"})
        clock.advance(61.0)
        after = await client.post("/api/login", json={"username": "ada", "password": "egal"})

    assert first.status_code == 401
    assert blocked.status_code == 429
    assert after.status_code == 401


async def test_login_success_resets_real_limiter() -> None:
    """Nach erfolgreichem Login beginnt das Budget des Schlüssels von vorn."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=3, clock=clock)
    user = _user_record(user_id=7, username="ada", password_hash=_hash_password("geheim123"))
    app = _make_app(FakeUserRepository([user]), FakeSessionStore(), limiter)

    async with _client(app) as client:
        await client.post("/api/login", json={"username": "ada", "password": "falsch"})
        await client.post("/api/login", json={"username": "ada", "password": "falsch"})
        success = await client.post("/api/login", json={"username": "ada", "password": "geheim123"})
        after = await client.post("/api/login", json={"username": "ada", "password": "falsch"})

    assert success.status_code == 200
    assert after.status_code == 401


async def test_login_limit_is_per_username() -> None:
    """Ein anderer Nutzername hat sein eigenes Budget."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=1, clock=clock)
    repository = FakeUserRepository(
        [
            _user_record(user_id=1, username="ada", password_hash=_hash_password("geheim123")),
            _user_record(user_id=2, username="bob", password_hash=_hash_password("geheim123")),
        ]
    )
    app = _make_app(repository, FakeSessionStore(), limiter)

    async with _client(app) as client:
        ada_first = await client.post("/api/login", json={"username": "ada", "password": "falsch"})
        ada_second = await client.post("/api/login", json={"username": "ada", "password": "falsch"})
        bob_first = await client.post("/api/login", json={"username": "bob", "password": "falsch"})

    assert ada_first.status_code == 401
    assert ada_second.status_code == 429
    assert bob_first.status_code == 401


async def test_login_limit_is_per_client() -> None:
    """Eine andere Client-Adresse hat ihr eigenes Budget."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=1, clock=clock)
    app = _make_app(FakeUserRepository(), FakeSessionStore(), limiter)

    async with _client(app, host="client-a") as client_a, _client(app, host="client-b") as client_b:
        first = await client_a.post("/api/login", json={"username": "ada", "password": "egal"})
        other = await client_b.post("/api/login", json={"username": "ada", "password": "egal"})
        blocked = await client_a.post("/api/login", json={"username": "ada", "password": "egal"})

    assert first.status_code == 401
    assert other.status_code == 401
    assert blocked.status_code == 429


# ---------------------------------------------------------------------------
# LoginRateLimiter: festes Fenster mit injizierbarer Uhr
# ---------------------------------------------------------------------------


def test_login_rate_limiter_allows_five_and_denies_sixth() -> None:
    """Fünf Versuche im Fenster sind erlaubt, der sechste wird verweigert."""
    clock = FakeClock()
    limiter = _login_rate_limiter(clock=clock)

    allowed = [limiter.allow("client-a|ada") for _ in range(5)]
    denied = limiter.allow("client-a|ada")

    assert allowed == [None] * 5
    assert isinstance(denied, int)
    assert 1 <= denied <= 60


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [
        (0.0, 60),
        (30.0, 30),
        (59.5, 1),
    ],
)
def test_login_rate_limiter_retry_after_counts_down(
    elapsed: float,
    expected: int,
) -> None:
    """Retry-After entspricht der Restzeit und ist mindestens eine Sekunde."""
    clock = FakeClock()
    limiter = _login_rate_limiter(clock=clock)
    for _ in range(5):
        limiter.allow("client-a|ada")
    clock.advance(elapsed)

    assert limiter.allow("client-a|ada") == expected


def test_login_rate_limiter_allows_again_after_window() -> None:
    """Nach Ablauf des Fensters ist derselbe Schlüssel wieder erlaubt."""
    clock = FakeClock()
    limiter = _login_rate_limiter(clock=clock)
    for _ in range(5):
        limiter.allow("client-a|ada")
    assert limiter.allow("client-a|ada") is not None

    clock.advance(60.0)

    assert limiter.allow("client-a|ada") is None


def test_login_rate_limiter_reset_clears_counter() -> None:
    """``reset`` löscht den Zähler, sodass der Schlüssel wieder erlaubt ist."""
    clock = FakeClock()
    limiter = _login_rate_limiter(clock=clock)
    for _ in range(5):
        limiter.allow("client-a|ada")
    assert limiter.allow("client-a|ada") is not None

    limiter.reset("client-a|ada")

    assert limiter.allow("client-a|ada") is None


def test_login_rate_limiter_isolates_keys() -> None:
    """Das Limit gilt pro Schlüssel; ein anderer Schlüssel bleibt erlaubt."""
    clock = FakeClock()
    limiter = _login_rate_limiter(clock=clock)
    for _ in range(5):
        limiter.allow("client-a|ada")

    assert limiter.allow("client-a|ada") is not None
    assert limiter.allow("client-a|bob") is None


_TRACKED_KEY_CAP = 4096


def test_login_rate_limiter_prunes_expired_keys_at_capacity() -> None:
    """Bei voller Schlüsseltabelle räumt der Limiter abgelaufene Fenster ab."""
    clock = FakeClock()
    limiter = _login_rate_limiter(clock=clock)
    for index in range(_TRACKED_KEY_CAP):
        limiter.allow(f"client-a|user-{index}")
    assert len(limiter._windows) == _TRACKED_KEY_CAP

    clock.advance(61.0)
    limiter.allow("client-a|late")

    assert len(limiter._windows) <= 2


def test_login_rate_limiter_keeps_live_keys_when_pruning() -> None:
    """Die Bereinigung entfernt nur abgelaufene, nicht noch gültige Fenster."""
    clock = FakeClock()
    limiter = _login_rate_limiter(clock=clock)
    for index in range(_TRACKED_KEY_CAP - 1):
        limiter.allow(f"client-a|user-{index}")
    clock.advance(30.0)
    limiter.allow("client-a|fresh")
    assert len(limiter._windows) == _TRACKED_KEY_CAP

    clock.advance(40.0)
    limiter.allow("client-a|late")

    assert "client-a|fresh" in limiter._windows
    assert len(limiter._windows) <= 2


def _next_lockout(limiter: Any, key: str) -> int:
    """Löst die nächste Sperre für ``key`` aus und liefert ihr Retry-After."""
    for _ in range(10):
        retry = limiter.allow(key)
        if retry is not None:
            return retry
    raise AssertionError(f"Für {key} wurde keine Sperre ausgelöst")


def test_login_rate_limiter_backoff_doubles_across_lockouts_and_caps() -> None:
    """Aufeinanderfolgende Sperrperioden verdoppeln das Retry-After bis zur Kappung."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=1, clock=clock)
    key = "client-a|ada"
    assert limiter.allow(key) is None

    retries: list[int] = []
    for _ in range(5):
        retry = _next_lockout(limiter, key)
        retries.append(retry)
        clock.advance(float(retry))

    assert retries == [60, 120, 240, 480, 900]


@pytest.mark.parametrize("rejections", [0, 1, 5, 10])
def test_login_rate_limiter_rejections_within_lockout_do_not_grow_backoff(
    rejections: int,
) -> None:
    """Abgelehnte Versuche während einer Sperre zählen nur einmal."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=1, clock=clock)
    key = "client-a|ada"
    assert limiter.allow(key) is None
    assert limiter.allow(key) == 60

    for _ in range(rejections):
        clock.advance(1.0)
        assert limiter.allow(key) is not None

    clock.advance(60.0)

    assert _next_lockout(limiter, key) == 120


def test_login_rate_limiter_reset_clears_backoff() -> None:
    """Nach erfolgreichem Login beginnt der Backoff wieder bei 60 Sekunden."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=1, clock=clock)
    key = "client-a|ada"
    assert limiter.allow(key) is None
    assert limiter.allow(key) == 60
    clock.advance(60.0)
    assert _next_lockout(limiter, key) == 120

    limiter.reset(key)

    assert limiter.allow(key) is None
    assert _next_lockout(limiter, key) == 60


def test_login_rate_limiter_prunes_backoff_state_with_expired_keys() -> None:
    """Die Bereinigung vergisst auch den Backoff abgelaufener Schlüssel."""
    clock = FakeClock()
    limiter = _login_rate_limiter(max_attempts=1, clock=clock)
    repeated = "client-a|repeat"
    assert limiter.allow(repeated) is None
    assert limiter.allow(repeated) == 60
    clock.advance(60.0)
    assert _next_lockout(limiter, repeated) == 120

    clock.advance(120.0)
    for index in range(_TRACKED_KEY_CAP):
        other = f"client-a|user-{index}"
        limiter.allow(other)
        limiter.allow(other)
    limiter.allow("client-a|late")

    assert limiter.allow(repeated) is None
    assert _next_lockout(limiter, repeated) == 60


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


async def test_session_cookie_replay_after_logout_is_rejected() -> None:
    """Nach Logout ist die alte Session-ID ungültig; ein Replay des Cookies ergibt 401."""
    repository = FakeUserRepository([_user_record(user_id=7)])
    store = FakeSessionStore(identity=_identity(user_id=7, csrf_secret="csrf-secret"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        before = await client.get("/api/session", cookies={_SESSION_COOKIE: "raw-session"})
        logout = await client.post(
            "/api/logout",
            headers={"X-CSRF-Token": "csrf-secret"},
            cookies={_SESSION_COOKIE: "raw-session"},
        )
        replay = await client.get("/api/session", cookies={_SESSION_COOKIE: "raw-session"})

    assert before.status_code == 200
    assert logout.status_code == 204
    assert store.deleted == ["raw-session"]
    assert replay.status_code == 401
    assert replay.headers.get("www-authenticate")
    assert store.get_calls == ["raw-session", "raw-session", "raw-session"]
