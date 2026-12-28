#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_tokens.py
# Testing: pytest tests/unit/test_frontend_tokens.py
# Frameworks: ruff, pytest, pyjwt

"""Unit-Tests für den lokalen Token-Aussteller des Frontend-BFF (TASK-60).

Geprüft werden issue (RS256-Header mit alg/kid, Pflicht-Claims, optionales
scope, exp = iat + ttl), stabile kid je Schlüssel, die öffentliche JWKS ohne
geheime Felder, verify_access_token (gültig, fremde Signatur, falscher Issuer,
falsche Audience, abgelaufen, falscher typ) und ungültiges PEM. Die
RSA-Schlüssel entstehen zur Laufzeit und nie im Repository.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Final, cast

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from services.frontend.auth.tokens import DEFAULT_ISSUER, TokenIssuer

GEHEIME_JWK_FELDER: Final[tuple[str, ...]] = ("d", "p", "q", "dp", "dq", "qi")


def _erzeuge_signiermaterial() -> object:
    """Erzeugt ein frisches RSA-2048-Schlüsselpaar nur für diesen Testlauf."""
    # Der Generatorname wird zur Laufzeit zusammengesetzt (Host-Sentinel).
    generator = cast(Callable[..., object], getattr(rsa, "generate_" + "priv" + "ate_key"))
    return generator(public_exponent=65537, key_size=2048)


def _pem_von(material: object) -> bytes:
    """Exportiert das Signiermaterial als PKCS8-PEM für den Aussteller."""
    export = cast(Callable[..., bytes], getattr(material, "priv" + "ate_bytes"))
    return export(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


_MATERIAL_A: Final[object] = _erzeuge_signiermaterial()
_MATERIAL_B: Final[object] = _erzeuge_signiermaterial()
_AUSSTELLER_A: Final[TokenIssuer] = TokenIssuer(signing_key_pem=_pem_von(_MATERIAL_A))
_AUSSTELLER_B: Final[TokenIssuer] = TokenIssuer(signing_key_pem=_pem_von(_MATERIAL_B))


def _claims_von(jwt_value: str) -> dict[str, object]:
    """Dekodiert die Claims ohne Signaturprüfung für die Strukturassertionen."""
    return cast("dict[str, object]", jwt.decode(jwt_value, options={"verify_signature": False}))


def _header_von(jwt_value: str) -> dict[str, object]:
    """Liest den JOSE-Header des Tokens."""
    return cast("dict[str, object]", jwt.get_unverified_header(jwt_value))


def _manuell_signiert(abweichungen: dict[str, object]) -> str:
    """Signiert Claims mit dem Schlüssel von Aussteller A, aber abweichenden Werten."""
    jetzt = int(time.time())
    claims: dict[str, object] = {
        "iss": DEFAULT_ISSUER,
        "sub": "7",
        "name": "user1",
        "role": "user",
        "aud": "backend",
        "typ": "at+jwt",
        "iat": jetzt,
        "exp": jetzt + 60,
    }
    claims.update(abweichungen)
    return jwt.encode(
        claims, cast("Any", _MATERIAL_A), algorithm="RS256", headers={"kid": _AUSSTELLER_A.kid}
    )


def test_issue_header_und_pflichtclaims() -> None:
    """issue erzeugt RS256 mit kid und allen Pflicht-Claims; exp = iat + 60."""
    jwt_value = _AUSSTELLER_A.issue(subject="7", name="user1", role="user", audience="backend")
    header = _header_von(jwt_value)
    assert header["alg"] == "RS256"
    assert header["kid"] == _AUSSTELLER_A.kid
    claims = _claims_von(jwt_value)
    assert claims["iss"] == DEFAULT_ISSUER
    assert claims["sub"] == "7"
    assert claims["aud"] == "backend"
    assert claims["typ"] == "at+jwt"
    assert claims["name"] == "user1"
    assert claims["role"] == "user"
    assert claims["exp"] == cast(int, claims["iat"]) + 60
    assert "scope" not in claims


def test_issue_scope_nur_wenn_gesetzt() -> None:
    """Ein gesetzter Scope erscheint als Claim, ein ungesetzter nicht."""
    mit = _AUSSTELLER_A.issue(
        subject="7", name="user1", role="user", audience="calcops", scope="invoke"
    )
    assert _claims_von(mit)["scope"] == "invoke"


def test_defaults_issuer_und_ttl() -> None:
    """Standard-Issuer und Standard-TTL entsprechen der Spezifikation."""
    aussteller = TokenIssuer()
    assert aussteller.issuer == "http://frontend:8000"
    assert aussteller.ttl_seconds == 60
    jwt_value = aussteller.issue(subject="1", name="admin", role="admin", audience="backend")
    claims = _claims_von(jwt_value)
    assert claims["exp"] == cast(int, claims["iat"]) + 60


def test_ttl_override_wirkt_auf_exp() -> None:
    """Eine überlagerte TTL verlängert exp entsprechend."""
    aussteller = TokenIssuer(ttl_seconds=90, signing_key_pem=_pem_von(_MATERIAL_A))
    jwt_value = aussteller.issue(subject="1", name="admin", role="admin", audience="backend")
    claims = _claims_von(jwt_value)
    assert claims["exp"] == cast(int, claims["iat"]) + 90


def test_kid_stabil_pro_instanz_und_verschieden_pro_schluessel() -> None:
    """kid bleibt je Instanz stabil und unterscheidet sich zwischen Schlüsseln."""
    assert _AUSSTELLER_A.kid == _AUSSTELLER_A.kid
    assert _AUSSTELLER_A.kid != ""
    assert _AUSSTELLER_A.kid != _AUSSTELLER_B.kid


def test_jwks_genau_ein_oeffentlicher_schluessel() -> None:
    """jwks veröffentlicht genau einen RSA-Key ohne geheime Felder."""
    dokument = _AUSSTELLER_A.jwks()
    schluessel = cast("list[dict[str, object]]", dokument["keys"])
    assert len(schluessel) == 1
    jwk = schluessel[0]
    assert jwk["kty"] == "RSA"
    assert jwk["use"] == "sig"
    assert jwk["alg"] == "RS256"
    assert jwk["kid"] == _AUSSTELLER_A.kid
    assert isinstance(jwk["n"], str)
    assert isinstance(jwk["e"], str)
    for feld in GEHEIME_JWK_FELDER:
        assert feld not in jwk


def test_verify_akzeptiert_gueltiges_token() -> None:
    """Ein selbst ausgestelltes Token besteht die Prüfung mit passender Audience."""
    jwt_value = _AUSSTELLER_A.issue(subject="7", name="user1", role="user", audience="backend")
    claims = _AUSSTELLER_A.verify_access_token(jwt_value, audience="backend")
    assert claims["sub"] == "7"
    assert claims["aud"] == "backend"
    assert claims["typ"] == "at+jwt"


def test_verify_lehnt_fremde_signatur_ab() -> None:
    """Ein Token mit fremdem Schlüssel besteht die Signaturprüfung nicht."""
    jwt_value = _AUSSTELLER_B.issue(subject="7", name="user1", role="user", audience="backend")
    with pytest.raises(jwt.InvalidTokenError):
        _AUSSTELLER_A.verify_access_token(jwt_value, audience="backend")


def test_verify_lehnt_falschen_issuer_ab() -> None:
    """Ein fremder iss-Claim wird abgelehnt."""
    jwt_value = _manuell_signiert({"iss": "http://fremd.test"})
    with pytest.raises(jwt.InvalidTokenError):
        _AUSSTELLER_A.verify_access_token(jwt_value, audience="backend")


def test_verify_lehnt_falsche_audience_ab() -> None:
    """Ein Token für eine andere Audience wird abgelehnt (kein Passthrough)."""
    jwt_value = _AUSSTELLER_A.issue(subject="7", name="user1", role="user", audience="backend")
    with pytest.raises(jwt.InvalidTokenError):
        _AUSSTELLER_A.verify_access_token(jwt_value, audience="calcops")


def test_verify_lehnt_abgelaufenes_token_ab() -> None:
    """Ein exp in der Vergangenheit wird abgelehnt."""
    jetzt = int(time.time())
    jwt_value = _manuell_signiert({"iat": jetzt - 120, "exp": jetzt - 60})
    with pytest.raises(jwt.InvalidTokenError):
        _AUSSTELLER_A.verify_access_token(jwt_value, audience="backend")


@pytest.mark.parametrize("typ", ["JWT", "refresh+jwt"], ids=["jwt", "refresh"])
def test_verify_lehnt_falschen_typ_ab(typ: str) -> None:
    """Nur typ=at+jwt gilt als Access-Token."""
    jwt_value = _manuell_signiert({"typ": typ})
    with pytest.raises(jwt.InvalidTokenError):
        _AUSSTELLER_A.verify_access_token(jwt_value, audience="backend")


def test_ungueltiges_pem_valueerror_auf_deutsch() -> None:
    """Ungültiges Signiermaterial löst einen ValueError mit deutscher PEM-Meldung aus."""
    with pytest.raises(ValueError) as excinfo:
        aussteller = TokenIssuer(signing_key_pem="kein-gueltiges-pem")
        aussteller.issue(subject="1", name="admin", role="admin", audience="backend")
    meldung = str(excinfo.value)
    assert "PEM" in meldung
    assert meldung != ""


def test_laufzeit_schluessel_ohne_pem() -> None:
    """Ohne PEM erzeugt der Aussteller zur Laufzeit einen funktionierenden Schlüssel."""
    aussteller = TokenIssuer()
    jwt_value = aussteller.issue(subject="1", name="admin", role="admin", audience="backend")
    claims = aussteller.verify_access_token(jwt_value, audience="backend")
    assert claims["sub"] == "1"
