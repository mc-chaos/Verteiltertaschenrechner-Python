#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_client_address.py
# Testing: pytest tests/unit/test_client_address.py
# Frameworks: ruff, pytest
"""Tests für die Client-Adresse hinter dem vertrauenswürdigen Proxy.

Das Frontend darf ``X-Forwarded-For`` nur auswerten, wenn die direkte
Peer-Adresse zum eigenen Proxy auflöst. Ungültige oder mehrdeutige
Header-Werte fallen auf die Peer-Adresse zurück.
"""

from __future__ import annotations

from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from starlette.requests import Request

import services.frontend.app as frontend_app
from services.frontend.app import create_frontend_app
from services.frontend.config import FrontendSettings
from tests.unit.support import (
    FakeSessionStore,
    FakeUserRepository,
    default_identity,
    default_user,
    frontend_settings,
)

_TRUSTED_PEER = "10.0.0.5"
_UNTRUSTED_PEER = "192.0.2.44"
_FORWARDED_CLIENT = "203.0.113.7"


def _request(peer: str, *, forwarded_for: str | None = None) -> Request:
    """Baut eine ASGI-Anfrage mit gesetzter Peer-Adresse und optionalem XFF.

    Args:
        peer: IP-Adresse des direkten Gegenübers.
        forwarded_for: Wert des ``X-Forwarded-For``-Headers oder ``None``.

    Returns:
        Starlette-Request mit den angegebenen Verbindungsdaten.
    """
    headers: list[tuple[bytes, bytes]] = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode()))
    scope: dict[str, Any] = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/login",
        "raw_path": b"/api/login",
        "query_string": b"",
        "headers": headers,
        "client": (peer, 12345),
        "server": ("testserver", 80),
    }
    return Request(cast(Any, scope))


def _resolve_trusted_only(host: str) -> set[str]:
    """Löst nur den vertrauenswürdigen Proxy-Namen auf."""
    return {_TRUSTED_PEER} if host == "webui" else set()


def test_client_address_ignores_forwarded_for_from_untrusted_peer() -> None:
    """Ein fremder Peer kann die Client-Adresse nicht per Header spoofen."""
    request = _request(_UNTRUSTED_PEER, forwarded_for=_FORWARDED_CLIENT)

    assert frontend_app.client_address(request, _resolve_trusted_only) == _UNTRUSTED_PEER


def test_client_address_uses_forwarded_for_from_trusted_proxy() -> None:
    """Der eigene Proxy liefert die echte Client-Adresse im Header."""
    request = _request(_TRUSTED_PEER, forwarded_for=_FORWARDED_CLIENT)

    assert frontend_app.client_address(request, _resolve_trusted_only) == _FORWARDED_CLIENT


@pytest.mark.parametrize(
    "forwarded_for",
    [
        "1.2.3.4, 5.6.7.8",
        "1.2.3.4,5.6.7.8",
        "not-an-ip",
        "",
    ],
)
def test_client_address_falls_back_to_peer_for_invalid_or_multiple_forwarded_for(
    forwarded_for: str,
) -> None:
    """Mehrwertige oder ungültige Header-Werte gelten nicht als Client-Adresse."""
    request = _request(_TRUSTED_PEER, forwarded_for=forwarded_for)

    assert frontend_app.client_address(request, _resolve_trusted_only) == _TRUSTED_PEER


def test_client_address_uses_peer_without_forwarded_for() -> None:
    """Ohne Header bleibt die Peer-Adresse maßgeblich."""
    request = _request(_TRUSTED_PEER)

    assert frontend_app.client_address(request, _resolve_trusted_only) == _TRUSTED_PEER


def test_settings_default_trusted_proxy_host_is_webui() -> None:
    """Der vertrauenswürdige Proxy heißt standardmäßig ``webui``."""
    assert FrontendSettings().trusted_proxy_host == "webui"


def test_settings_reads_trusted_proxy_host_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """``TRUSTED_PROXY_HOST`` überschreibt den Default."""
    monkeypatch.setenv("TRUSTED_PROXY_HOST", "edge")

    assert FrontendSettings.from_env().trusted_proxy_host == "edge"


class _RecordingLoginLimiter:
    """Login-Limiter, der die Schlüssel seiner Aufrufe aufzeichnet."""

    def __init__(self) -> None:
        """Initialisiert das Aufrufprotokoll."""
        self.allow_calls: list[str] = []
        self.reset_calls: list[str] = []

    def allow(self, key: str) -> int | None:
        """Zeichnet den Schlüssel auf und erlaubt den Versuch."""
        self.allow_calls.append(key)
        return None

    def reset(self, key: str) -> None:
        """Zeichnet das Zurücksetzen eines Schlüssels auf."""
        self.reset_calls.append(key)


def _login_app(limiter: _RecordingLoginLimiter) -> FastAPI:
    """Baut eine App mit injizierten Auth-Fakes und aufzeichnendem Limiter."""
    return create_frontend_app(
        settings=frontend_settings(),
        user_repository=FakeUserRepository([default_user()]),
        session_store=FakeSessionStore(default_identity()),
        login_rate_limiter=limiter,
    )


async def _post_login(app: FastAPI, peer: str, forwarded_for: str) -> None:
    """Schickt einen fehlschlagenden Login mit gesetzter Peer-Adresse und XFF."""
    transport = httpx.ASGITransport(app=app, client=(peer, 1234))
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        await client.post(
            "/api/login",
            headers={"X-Forwarded-For": forwarded_for},
            json={"username": "ada", "password": "falsch"},
        )


async def test_login_limiter_key_uses_forwarded_for_from_trusted_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Vom eigenen Proxy gemeldete Adressen bilden den Limiter-Schlüssel."""
    limiter = _RecordingLoginLimiter()
    app = _login_app(limiter)
    monkeypatch.setattr(frontend_app, "_resolve_host", _resolve_trusted_only)

    await _post_login(app, _TRUSTED_PEER, _FORWARDED_CLIENT)

    assert limiter.allow_calls == [f"{_FORWARDED_CLIENT}|ada"]


async def test_login_limiter_key_ignores_forwarded_for_from_untrusted_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein gefälschter Header eines fremden Peers landet nicht im Schlüssel."""
    limiter = _RecordingLoginLimiter()
    app = _login_app(limiter)
    monkeypatch.setattr(frontend_app, "_resolve_host", _resolve_trusted_only)

    await _post_login(app, _UNTRUSTED_PEER, _FORWARDED_CLIENT)

    assert limiter.allow_calls == [f"{_UNTRUSTED_PEER}|ada"]
