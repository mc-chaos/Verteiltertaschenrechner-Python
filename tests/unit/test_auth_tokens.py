#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_tokens.py
# Testing: pytest tests/unit/test_auth_tokens.py
# Frameworks: ruff, pytest
"""Unit-Tests für den lokalen RS256-Token-Aussteller und seine JWKS.

Die Tests dekodieren jedes Token mit dem öffentlichen Schlüssel aus
``TokenIssuer.jwks()``; damit ist gleichzeitig belegt, dass Header-``kid``,
Signatur und veröffentlichter Schlüssel zusammenpassen.
"""

from typing import Any, cast

import jwt
import pytest
from jwt.algorithms import RSAAlgorithm

from services.frontend.auth.tokens import TokenIssuer

_ISSUER = "http://frontend:8000"
_ALLOWED_JWK_PARAMETERS = {"kty", "use", "alg", "kid", "n", "e"}
_SECRET_JWK_PARAMETERS = {"d", "p", "q", "dp", "dq", "qi", "oth"}


def _jwk_for(issuer: TokenIssuer) -> dict[str, Any]:
    """Liefert den öffentlichen JWK, der zum ``kid`` des Ausstellers passt."""
    keys = cast(list[dict[str, Any]], issuer.jwks()["keys"])
    matching = [key for key in keys if key.get("kid") == issuer.kid]
    assert len(matching) == 1, "Die JWKS muss genau einen Schlüssel zum kid enthalten."
    return matching[0]


def _public_key(issuer: TokenIssuer) -> Any:
    """Baut den öffentlichen Prüfschlüssel aus der JWKS."""
    return RSAAlgorithm.from_jwk(_jwk_for(issuer))


def _decode(
    issuer: TokenIssuer,
    token: str,
    *,
    audience: str = "backend",
    issuer_name: str = _ISSUER,
) -> dict[str, Any]:
    """Dekodiert und prüft ein Token mit dem veröffentlichten Schlüssel."""
    return jwt.decode(
        token,
        _public_key(issuer),
        algorithms=["RS256"],
        audience=audience,
        issuer=issuer_name,
    )


def test_issue_produces_rs256_token_with_complete_claims() -> None:
    """Ein Token trägt RS256/kid im Header und alle vereinbarten Claims im Payload."""
    issuer = TokenIssuer(issuer=_ISSUER, ttl_seconds=60)

    token = issuer.issue(
        subject="42",
        name="Ada Lovelace",
        role="admin",
        audience="backend",
    )

    header = jwt.get_unverified_header(token)
    payload = _decode(issuer, token)
    assert header["alg"] == "RS256"
    assert header["kid"] == issuer.kid
    assert payload["iss"] == _ISSUER
    assert payload["sub"] == "42"
    assert payload["aud"] == "backend"
    assert payload["typ"] == "at+jwt"
    assert payload["name"] == "Ada Lovelace"
    assert payload["role"] == "admin"
    assert "scope" not in payload
    assert isinstance(payload["iat"], int)
    assert payload["exp"] - payload["iat"] == 60


@pytest.mark.parametrize("ttl", [1, 60, 300])
def test_issue_sets_exp_to_iat_plus_ttl(ttl: int) -> None:
    """``exp`` liegt exakt ``ttl_seconds`` nach ``iat``."""
    issuer = TokenIssuer(issuer=_ISSUER, ttl_seconds=ttl)

    payload = _decode(
        issuer,
        issuer.issue(subject="1", name="Ada", role="user", audience="backend"),
    )

    assert payload["exp"] - payload["iat"] == ttl


def test_issue_includes_scope_only_when_given() -> None:
    """``scope`` erscheint nur, wenn er explizit übergeben wird."""
    issuer = TokenIssuer(issuer=_ISSUER)

    with_scope = _decode(
        issuer,
        issuer.issue(
            subject="1",
            name="Ada",
            role="user",
            audience="calcops",
            scope="invoke",
        ),
        audience="calcops",
    )
    without_scope = _decode(
        issuer,
        issuer.issue(subject="1", name="Ada", role="user", audience="calcops"),
        audience="calcops",
    )

    assert with_scope["scope"] == "invoke"
    assert "scope" not in without_scope


def test_issue_binds_token_to_exactly_one_audience() -> None:
    """``aud`` ist ein einzelner String; eine fremde Audience wird abgewiesen."""
    issuer = TokenIssuer(issuer=_ISSUER)

    token = issuer.issue(subject="1", name="Ada", role="user", audience="backend")
    payload = _decode(issuer, token)

    assert isinstance(payload["aud"], str)
    assert payload["aud"] == "backend"
    with pytest.raises(jwt.InvalidAudienceError):
        _decode(issuer, token, audience="calcops")


def test_issue_uses_configured_issuer() -> None:
    """Ein abweichender ``issuer`` erscheint im Claim und wird dann geprüft."""
    custom_issuer = "https://idp.example.test"
    issuer = TokenIssuer(issuer=custom_issuer)
    token = issuer.issue(subject="1", name="Ada", role="user", audience="backend")

    payload = _decode(issuer, token, issuer_name=custom_issuer)

    assert payload["iss"] == custom_issuer
    with pytest.raises(jwt.InvalidIssuerError):
        _decode(issuer, token)


def test_jwks_exposes_only_public_rsa_parameters() -> None:
    """Die JWKS enthält ausschließlich die öffentlichen Parameter des Schlüssels."""
    issuer = TokenIssuer()

    keys = cast(list[dict[str, Any]], issuer.jwks()["keys"])

    assert keys
    for key in keys:
        assert set(key) == _ALLOWED_JWK_PARAMETERS
        assert key["kty"] == "RSA"
        assert key["use"] == "sig"
        assert key["alg"] == "RS256"
        assert _SECRET_JWK_PARAMETERS.isdisjoint(key)
    assert _jwk_for(issuer)["kid"] == issuer.kid


def test_kid_is_stable_per_instance_and_distinct_across_instances() -> None:
    """Eine Instanz behält ihren ``kid``; zwei Instanzen erzeugen verschiedene Schlüssel."""
    first = TokenIssuer()
    second = TokenIssuer()

    assert first.kid == first.kid
    assert first.kid != second.kid
    assert _jwk_for(first)["kid"] == first.kid
    assert _jwk_for(second)["kid"] == second.kid
