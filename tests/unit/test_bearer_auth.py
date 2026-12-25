#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_bearer_auth.py
# Testing: pytest tests/unit/test_bearer_auth.py
# Frameworks: ruff, pytest
"""Unit-Tests für die dienst-interne Bearer-Token-Validierung.

Alle Tokens stammen aus dem echten :class:`TokenIssuer`, damit Signatur,
``kid`` und JWKS zusammenwirken. Negative Fälle entstehen durch einen
Validator mit fremdem Erwartungswert oder durch Tokens eines anderen
Ausstellers.
"""

import base64
import json
from typing import Any, cast

import httpx
import jwt
import pytest
from jwt.algorithms import RSAAlgorithm

from services.frontend.auth.tokens import TokenIssuer
from services.shared.bearer_auth import (
    BearerTokenValidator,
    InsufficientScopeError,
    InvalidTokenError,
    JwksKeyResolver,
    StaticKeyResolver,
    TokenAuthError,
    TokenIdentity,
)
from tests.unit.support import FakeClock as _FakeClock
from tests.unit.support import issuer as _issuer

_ISSUER = "http://frontend:8000"
_BACKEND = "backend"
_OTHER_ISSUER = "http://frontend-other:8000"


def _fresh_issuer(*, issuer: str = _ISSUER, ttl_seconds: int = 60) -> TokenIssuer:
    """Erzeugt bewusst einen neuen Aussteller mit eigenem Schlüssel."""
    return TokenIssuer(issuer=issuer, ttl_seconds=ttl_seconds)


def _public_key(issuer: TokenIssuer) -> Any:
    """Liest den öffentlichen Schlüssel zum ``kid`` aus der JWKS."""
    keys = cast(list[dict[str, Any]], issuer.jwks()["keys"])
    matching = [key for key in keys if key.get("kid") == issuer.kid]
    assert len(matching) == 1
    return RSAAlgorithm.from_jwk(matching[0])


def _validator(*issuers: TokenIssuer, expected_issuer: str = _ISSUER) -> BearerTokenValidator:
    """Baut einen Validator, der die Schlüssel der übergebenen Aussteller kennt."""
    keys: dict[str | None, object] = {}
    for issuer in issuers:
        keys[issuer.kid] = _public_key(issuer)
    return BearerTokenValidator(StaticKeyResolver(keys), issuer=expected_issuer)


def _token(
    issuer: TokenIssuer,
    *,
    subject: str = "42",
    name: str = "Ada",
    role: str = "user",
    audience: str = _BACKEND,
    scope: str | None = None,
) -> str:
    """Stellt ein Token mit den gewünschten Claims aus."""
    return issuer.issue(
        subject=subject,
        name=name,
        role=role,
        audience=audience,
        scope=scope,
    )


def _bearer(token: str) -> str:
    """Verpackt ein Token in den Authorization-Header-Wert."""
    return f"Bearer {token}"


@pytest.mark.parametrize(
    "authorization",
    [None, "", "Basic YWJj", "Bearer", "Bearer "],
    ids=["missing", "empty", "wrong-scheme", "no-separator", "no-token"],
)
async def test_missing_or_malformed_authorization_is_rejected(authorization: str | None) -> None:
    """Fehlender Header, fremdes Schema und leerer Token werden abgewiesen."""
    validator = _validator(_issuer())

    with pytest.raises(InvalidTokenError):
        await validator.validate(authorization, audience=_BACKEND)


async def test_token_with_unknown_kid_is_rejected() -> None:
    """Ein Token eines fremden Ausstellers ist unbekannt, wenn dessen kid fehlt."""
    known = _issuer()
    foreign = _fresh_issuer()

    with pytest.raises(InvalidTokenError):
        await _validator(known).validate(_bearer(_token(foreign)), audience=_BACKEND)


async def test_token_with_wrong_signature_for_known_kid_is_rejected() -> None:
    """Passt die Signatur nicht zum aufgelösten Schlüssel, wird abgewiesen."""
    signing = _issuer()
    foreign = _fresh_issuer()
    validator = BearerTokenValidator(
        StaticKeyResolver({signing.kid: _public_key(foreign)}),
        issuer=_ISSUER,
    )

    with pytest.raises(InvalidTokenError):
        await validator.validate(_bearer(_token(signing)), audience=_BACKEND)


async def test_tampered_payload_with_unchanged_signature_is_rejected() -> None:
    """Eine nachträglich geänderte Payload bei alter Signatur wird abgewiesen."""
    issuer = _issuer()
    header, payload, signature = _token(issuer, role="user").split(".")

    padded = payload + "=" * (-len(payload) % 4)
    claims = json.loads(base64.urlsafe_b64decode(padded))
    claims["role"] = "admin"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    tampered = f"{header}.{forged}.{signature}"

    # Die Manipulation ist wirksam: nur die Signatur passt nicht mehr zur Payload.
    assert jwt.decode(tampered, options={"verify_signature": False})["role"] == "admin"

    with pytest.raises(InvalidTokenError):
        await _validator(issuer).validate(_bearer(tampered), audience=_BACKEND)


async def test_token_with_wrong_issuer_is_rejected() -> None:
    """Der ``iss``-Claim muss dem konfigurierten Aussteller entsprechen."""
    foreign = _issuer(issuer=_OTHER_ISSUER)

    with pytest.raises(InvalidTokenError):
        await _validator(foreign).validate(_bearer(_token(foreign)), audience=_BACKEND)


async def test_token_with_wrong_audience_is_rejected() -> None:
    """Ein Token für einen anderen Empfänger ist für ``backend`` ungültig."""
    issuer = _issuer()

    with pytest.raises(InvalidTokenError):
        await _validator(issuer).validate(
            _bearer(_token(issuer, audience="calcops")),
            audience=_BACKEND,
        )


async def test_expired_token_is_rejected() -> None:
    """Ein Token mit ``exp`` in der Vergangenheit wird abgewiesen."""
    expired_issuer = _issuer(ttl_seconds=-60)

    with pytest.raises(InvalidTokenError):
        await _validator(expired_issuer).validate(
            _bearer(_token(expired_issuer)),
            audience=_BACKEND,
        )


async def test_token_with_empty_subject_is_rejected() -> None:
    """Ein leerer ``sub``-Claim gilt als fehlende Identität."""
    issuer = _issuer()

    with pytest.raises(InvalidTokenError):
        await _validator(issuer).validate(_bearer(_token(issuer, subject="")), audience=_BACKEND)


async def test_valid_token_yields_identity_with_parsed_scopes() -> None:
    """Ein gültiges Token liefert Subjekt, Anzeigename, Rolle und Scopes."""
    issuer = _issuer()

    identity = await _validator(issuer).validate(
        _bearer(_token(issuer, subject="7", name="Ada Lovelace", role="admin", scope="read write")),
        audience=_BACKEND,
    )

    assert identity == TokenIdentity(
        subject="7",
        name="Ada Lovelace",
        role="admin",
        scopes=frozenset({"read", "write"}),
    )


async def test_required_scope_must_be_contained_in_scope_claim() -> None:
    """Ein geforderter Scope muss als Leerzeichen-getrenntes Wort enthalten sein."""
    issuer = _issuer()
    validator = _validator(issuer)

    identity = await validator.validate(
        _bearer(_token(issuer, scope="read invoke")),
        audience=_BACKEND,
        required_scope="invoke",
    )

    assert identity.scopes == frozenset({"read", "invoke"})


@pytest.mark.parametrize("scope", [None, "", "read"])
async def test_missing_required_scope_raises_insufficient_scope(scope: str | None) -> None:
    """Fehlt der geforderte Scope, unterscheidet sich der Fehler vom Token-Fehler."""
    issuer = _issuer()

    with pytest.raises(InsufficientScopeError):
        await _validator(issuer).validate(
            _bearer(_token(issuer, scope=scope)),
            audience=_BACKEND,
            required_scope="invoke",
        )


async def test_required_scope_is_optional() -> None:
    """Ohne ``required_scope`` ist ein Token ohne ``scope``-Claim gültig."""
    issuer = _issuer()

    identity = await _validator(issuer).validate(_bearer(_token(issuer)), audience=_BACKEND)

    assert identity.scopes == frozenset()


async def test_error_types_share_token_auth_base() -> None:
    """Beide Fehlerarten sind als ``TokenAuthError`` fangbar."""
    assert issubclass(InvalidTokenError, TokenAuthError)
    assert issubclass(InsufficientScopeError, TokenAuthError)


_JWKS_URL = "http://frontend:8000/.well-known/jwks.json"


def _jwks_response(issuer: TokenIssuer) -> httpx.Response:
    """Baut eine erfolgreiche JWKS-Antwort für einen Aussteller."""
    return httpx.Response(200, json=issuer.jwks())


async def test_repeated_unknown_kid_triggers_at_most_one_jwks_fetch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Wiederholte unbekannte ``kid``s lösen innerhalb der Abkühlzeit nur einen Abruf aus."""
    clock = _FakeClock()
    fetches: list[str] = []

    async def fake_get(_client: httpx.AsyncClient, url: str, **_kwargs: object) -> httpx.Response:
        fetches.append(url)
        return _jwks_response(_issuer())

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    resolver = JwksKeyResolver(_JWKS_URL, clock=clock)

    for index in range(5):
        assert await resolver.resolve(f"unbekannt-{index}") is None

    assert len(fetches) == 1


async def test_reload_after_cooldown_sees_rotated_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nach Ablauf der Abkühlzeit macht ein erneuter Abruf einen rotierten Schlüssel sichtbar."""
    clock = _FakeClock()
    old_issuer = _issuer()
    new_issuer = _fresh_issuer()
    responses = [_jwks_response(old_issuer), _jwks_response(new_issuer)]
    fetches: list[str] = []

    async def fake_get(_client: httpx.AsyncClient, url: str, **_kwargs: object) -> httpx.Response:
        fetches.append(url)
        return responses[min(len(fetches) - 1, len(responses) - 1)]

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    resolver = JwksKeyResolver(_JWKS_URL, clock=clock)

    assert await resolver.resolve("unbekannt") is None
    assert await resolver.resolve("unbekannt-2") is None
    assert len(fetches) == 1

    clock.advance(3600)

    assert await resolver.resolve(new_issuer.kid) is not None
    assert len(fetches) == 2


async def test_preload_fetches_jwks_at_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """``preload`` lädt die JWKS einmalig vor, damit der erste Request nicht blockiert."""
    fetches: list[str] = []

    async def fake_get(_client: httpx.AsyncClient, url: str, **_kwargs: object) -> httpx.Response:
        fetches.append(url)
        return _jwks_response(_issuer())

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    resolver = JwksKeyResolver(_JWKS_URL)

    assert await resolver.preload() is True
    assert fetches == [_JWKS_URL]


async def test_preload_failure_is_fail_closed_and_does_not_raise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein fehlgeschlagener Preload meldet ``False`` und die Auflösung bleibt fail-closed."""
    fetches: list[str] = []

    async def failing_get(
        _client: httpx.AsyncClient, url: str, **_kwargs: object
    ) -> httpx.Response:
        fetches.append(url)
        raise httpx.ConnectError("Aussteller nicht erreichbar")

    monkeypatch.setattr(httpx.AsyncClient, "get", failing_get)
    resolver = JwksKeyResolver(_JWKS_URL)

    assert await resolver.preload() is False
    assert fetches == [_JWKS_URL]
    assert await resolver.resolve("unbekannt") is None
    assert fetches == [_JWKS_URL, _JWKS_URL]


async def test_network_failure_is_fail_closed_and_throttled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein Netzwerkfehler liefert ``None`` und wird ebenfalls gedrosselt."""
    clock = _FakeClock()
    fetches: list[str] = []

    async def failing_get(
        _client: httpx.AsyncClient, url: str, **_kwargs: object
    ) -> httpx.Response:
        fetches.append(url)
        raise httpx.ConnectError("Aussteller nicht erreichbar")

    monkeypatch.setattr(httpx.AsyncClient, "get", failing_get)
    resolver = JwksKeyResolver(_JWKS_URL, clock=clock)

    for index in range(5):
        assert await resolver.resolve(f"unbekannt-{index}") is None

    assert len(fetches) == 1
