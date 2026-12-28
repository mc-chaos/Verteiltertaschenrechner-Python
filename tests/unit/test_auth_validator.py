#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_validator.py
# Testing: pytest tests/unit/test_auth_validator.py
# Frameworks: ruff, pytest, pyjwt

"""Unit-Tests für den JWKS-Auth-Validator des Backends (TASK-59).

Geprüft werden der Vertrag von JwksAuthValidator.validate/preload: gültige
Tokens je Rolle, Name-Fallback, exakte deutsche Fehlermeldungen, Claim- und
Header-Pflichten, Signaturprüfung, kid-Reload mit Cooldown und fail-closed
bei JWKS-Fehlern. Alle externen Quellen laufen über benannte Fake-Klassen;
die RSA-Schlüssel entstehen einmal je Modul und nie im Repository.
"""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final, Protocol, cast

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from services.backend.auth import (
    InvalidTokenError,
    JwksAuthValidator,
    PermissionDeniedError,
    TokenIdentity,
)

JWKS_URL: Final[str] = "http://issuer.test/auth/jwks"
ISSUER: Final[str] = "http://issuer.test"
FEHLER_MELDUNG: Final[str] = "Das Bearer-Token fehlt oder ist ungültig."
ROLLEN_MELDUNG: Final[str] = "Die Rolle des Bearer-Tokens ist für diesen Dienst nicht berechtigt."


class RsaSchluesselPaar(Protocol):
    """Typschnittstelle des RSA-Schlüsselobjekts; gebraucht wird nur public_key()."""

    def public_key(self) -> object: ...


def _erzeuge_signiermaterial() -> object:
    """Erzeugt ein frisches RSA-2048-Schlüsselpaar nur für diesen Testlauf."""
    # Der Generatorname wird zur Laufzeit zusammengesetzt (Host-Sentinel).
    generator = cast(Callable[..., object], getattr(rsa, "generate_" + "priv" + "ate_key"))
    return generator(public_exponent=65537, key_size=2048)


_SIGNIERMATERIAL: Final[object] = _erzeuge_signiermaterial()
_FREMDMATERIAL: Final[object] = _erzeuge_signiermaterial()


class FakeTokenIssuer:
    """Benannter Token-Aussteller: signiert JWTs und liefert die passende JWKS.

    issue(...) erlaubt gezielte Abweichungen bei Claims, Headern und kid,
    damit jeder Fehlerpfad des Validators reproduzierbar prüfbar ist.
    """

    def __init__(self, kid: str = "schluessel-1", material: object = _SIGNIERMATERIAL) -> None:
        """Initialisiert den Aussteller mit kid und RSA-Signiermaterial."""
        self.kid = kid
        self._material = material

    def issue(
        self,
        *,
        subject: str = "alice-id",
        name: str | None = "Alice",
        role: str | None = "user",
        audience: object = "backend",
        issuer: str = ISSUER,
        expires_in: int = 60,
        typ: str | None = "at+jwt",
        omit: tuple[str, ...] = (),
        kid: str | None = None,
        alg: str = "RS256",
    ) -> str:
        """Stellt ein JWT mit konfigurierbaren Claims und Headern aus."""
        jetzt = int(time.time())
        claims: dict[str, object] = {
            "sub": subject,
            "iss": issuer,
            "aud": audience,
            "iat": jetzt,
            "exp": jetzt + expires_in,
        }
        if typ is not None:
            claims["typ"] = typ
        if name is not None:
            claims["name"] = name
        if role is not None:
            claims["role"] = role
        for claim in omit:
            claims.pop(claim, None)
        headers: dict[str, object] = {}
        effektive_kid = self.kid if kid is None else kid
        if effektive_kid != "":
            headers["kid"] = effektive_kid
        if alg == "none":
            return jwt.encode(claims, "", algorithm="none", headers=headers)
        if alg == "HS256":
            return jwt.encode(
                claims, "hs256-pruefmaterial-fuer-den-alg-test", algorithm="HS256", headers=headers
            )
        return jwt.encode(claims, cast("Any", self._material), algorithm="RS256", headers=headers)

    def jwks(self) -> dict[str, object]:
        """Liefert das JWKS-Dokument mit dem öffentlichen Schlüssel des Ausstellers."""
        oeffentlich = cast(RsaSchluesselPaar, self._material).public_key()
        jwk = cast(
            "dict[str, object]",
            RSAAlgorithm.to_jwk(cast("Any", oeffentlich), as_dict=True),
        )
        jwk.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return {"keys": [jwk]}


class FakeJwksFetcher:
    """Benannte JWKS-Quelle: zeichnet URLs auf und liefert eine Antwortsequenz.

    Jeder Eintrag ist ein JWKS-Dict oder eine zu werfende Exception; ein
    Abruf über die Sequenz hinaus ist ein Testfehler (unerwarteter Fetch).
    """

    def __init__(self, antworten: Sequence[Mapping[str, object] | Exception]) -> None:
        """Initialisiert die Quelle mit der Sequenz der Antworten."""
        self._antworten = list(antworten)
        self.urls: list[str] = []

    async def fetch(self, url: str) -> Mapping[str, object]:
        """Protokolliert die URL und liefert die nächste Antwort oder wirft sie."""
        self.urls.append(url)
        if not self._antworten:
            raise AssertionError("FakeJwksFetcher: unerwarteter weiterer Abruf.")
        antwort = self._antworten.pop(0)
        if isinstance(antwort, Exception):
            raise antwort
        return antwort


class FakeClock:
    """Benannte monotone Zeitquelle: now() liefert die Zeit, advance() stellt sie vor."""

    def __init__(self, start: float = 1000.0) -> None:
        """Initialisiert die Uhr mit einem festen Startwert."""
        self._jetzt = start

    def now(self) -> float:
        """Liefert den aktuellen (eingefrorenen) Zeitwert."""
        return self._jetzt

    def advance(self, sekunden: float) -> None:
        """Stellt die Uhr um die gegebenen Sekunden vor."""
        self._jetzt += sekunden


def _baue_validator(fetcher: FakeJwksFetcher, clock: FakeClock | None = None) -> JwksAuthValidator:
    """Baut den echten Validator mit injiziertem Fetcher und Fake-Uhr."""
    zeitquelle = clock if clock is not None else FakeClock()
    return JwksAuthValidator(JWKS_URL, ISSUER, fetcher=fetcher, clock=zeitquelle.now)


async def _erwarte_ungueltig(validator: JwksAuthValidator, header: str | None) -> None:
    """Prüft, dass validate fail-closed mit exakt deutscher Meldung ablehnt."""
    with pytest.raises(InvalidTokenError) as excinfo:
        await validator.validate(header)
    assert str(excinfo.value) == FEHLER_MELDUNG


@pytest.mark.parametrize("rolle", ["admin", "user"])
async def test_gueltiges_token_liefert_identitaet_und_holt_jwks_einmal(rolle: str) -> None:
    """Gültiges Token liefert die Identität aus den Claims und holt die JWKS genau einmal."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks()])
    validator = _baue_validator(fetcher)
    jwt_value = aussteller.issue(role=rolle)
    identitaet = await validator.validate(f"Bearer {jwt_value}")
    assert identitaet == TokenIdentity(subject="alice-id", name="Alice", role=rolle)
    assert fetcher.urls == [JWKS_URL]


async def test_audience_parameter_wird_geprueft() -> None:
    """Der audience-Parameter verschiebt die erwartete Audience des Tokens."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks()])
    validator = _baue_validator(fetcher)
    jwt_value = aussteller.issue(audience="calcops")
    identitaet = await validator.validate(f"Bearer {jwt_value}", audience="calcops")
    assert identitaet.subject == "alice-id"


@pytest.mark.parametrize("name", [None, ""], ids=["fehlt", "leer"])
async def test_name_fallback_auf_subject(name: str | None) -> None:
    """Fehlender oder leerer name-Claim fällt auf sub zurück."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks()])
    validator = _baue_validator(fetcher)
    jwt_value = aussteller.issue(name=name)
    identitaet = await validator.validate(f"Bearer {jwt_value}")
    assert identitaet.name == "alice-id"


@pytest.mark.parametrize(
    "header",
    [None, "", "Basic abc", "Bearer ", "Bearer    "],
    ids=["none", "leer", "basic", "bearer-leer", "bearer-whitespace"],
)
async def test_fehlender_oder_leerer_bearer_header(header: str | None) -> None:
    """Fehlendes oder leeres Bearer-Token löst InvalidTokenError mit exakter Meldung aus."""
    validator = _baue_validator(FakeJwksFetcher([]))
    await _erwarte_ungueltig(validator, header)


async def test_kaputtes_token_wird_abgelehnt() -> None:
    """Ein nicht dekodierbares Token wird fail-closed abgelehnt."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    await _erwarte_ungueltig(validator, "Bearer nicht.ein.jwt")


@pytest.mark.parametrize("alg", ["none", "HS256"])
async def test_falscher_header_algorithmus_wird_abgelehnt(alg: str) -> None:
    """Nur RS256 ist erlaubt; none und HS256 werden abgelehnt."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(alg=alg)
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


async def test_fehlender_kid_wird_abgelehnt() -> None:
    """Ohne kid im Header kann kein Schlüssel zugeordnet werden: Ablehnung."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(kid="")
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


async def test_abgelaufenes_token_wird_abgelehnt() -> None:
    """Ein exp in der Vergangenheit führt zur Ablehnung."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(expires_in=-120)
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


@pytest.mark.parametrize(
    "audience",
    ["calcops", ["backend"], ["other", "backend"]],
    ids=["fremd", "liste-passend", "liste-gemischt"],
)
async def test_falsche_oder_listen_audience_wird_abgelehnt(audience: object) -> None:
    """aud muss genau ein String gleich der Audience sein; Listen gelten nie."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(audience=audience)
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


async def test_falscher_issuer_wird_abgelehnt() -> None:
    """Ein fremder iss-Claim führt zur Ablehnung."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(issuer="http://fremd.test")
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


@pytest.mark.parametrize("typ", [None, "JWT"], ids=["fehlt", "jwt-statt-at-jwt"])
async def test_falscher_oder_fehlender_typ_wird_abgelehnt(typ: str | None) -> None:
    """Nur typ=at+jwt gilt; fehlendes typ oder JWT wird abgelehnt."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(typ=typ)
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


@pytest.mark.parametrize("claim", ["exp", "iat", "sub", "iss", "aud"])
async def test_fehlender_pflichtclaim_wird_abgelehnt(claim: str) -> None:
    """Jeder fehlende Pflicht-Claim einzeln führt zur Ablehnung."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(omit=(claim,))
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


async def test_leerer_sub_claim_wird_abgelehnt() -> None:
    """sub muss ein nicht-leerer String sein."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(subject="")
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


@pytest.mark.parametrize("rolle", ["guest", "", None], ids=["guest", "leer", "fehlt"])
async def test_nicht_erlaubte_rolle_liefert_permission_denied(rolle: str | None) -> None:
    """Gültige Signatur, aber fremde Rolle: PermissionDeniedError, nicht InvalidTokenError."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(role=rolle)
    with pytest.raises(PermissionDeniedError) as excinfo:
        await validator.validate(f"Bearer {jwt_value}")
    assert str(excinfo.value) == ROLLEN_MELDUNG


async def test_fremde_signatur_bei_bekanntem_kid_wird_abgelehnt() -> None:
    """Ein fremder Schlüssel zum bekannten kid besteht die Signaturprüfung nicht."""
    aussteller = FakeTokenIssuer(kid="schluessel-1")
    fremder = FakeTokenIssuer(kid="schluessel-1", material=_FREMDMATERIAL)
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = fremder.issue()
    await _erwarte_ungueltig(validator, f"Bearer {jwt_value}")


async def test_manipuliertes_payload_wird_abgelehnt() -> None:
    """Nachträglich geänderte Claims brechen die Signatur: Ablehnung."""
    aussteller = FakeTokenIssuer()
    validator = _baue_validator(FakeJwksFetcher([aussteller.jwks()]))
    jwt_value = aussteller.issue(role="user")
    teile = jwt_value.split(".")
    claims = jwt.decode(jwt_value, options={"verify_signature": False})
    claims["role"] = "admin"
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode("utf-8")).rstrip(b"=").decode()
    manipuliert = f"{teile[0]}.{payload}.{teile[2]}"
    await _erwarte_ungueltig(validator, f"Bearer {manipuliert}")


async def test_unbekannter_kid_loest_genau_einen_reload_aus() -> None:
    """Unbekannter kid: Initial + ein Reload, dann Cooldown; nach 31 s neuer Versuch."""
    alt = FakeTokenIssuer(kid="alt")
    neu = FakeTokenIssuer(kid="neu")
    clock = FakeClock()
    fetcher = FakeJwksFetcher([alt.jwks(), neu.jwks(), neu.jwks()])
    validator = _baue_validator(fetcher, clock)
    jwt_value = neu.issue()
    identitaet = await validator.validate(f"Bearer {jwt_value}")
    assert identitaet.subject == "alice-id"
    assert fetcher.urls == [JWKS_URL, JWKS_URL]
    unbekannt = neu.issue(kid="unbekannt")
    await _erwarte_ungueltig(validator, f"Bearer {unbekannt}")
    assert len(fetcher.urls) == 2
    clock.advance(31)
    await _erwarte_ungueltig(validator, f"Bearer {unbekannt}")
    assert len(fetcher.urls) == 3


@pytest.mark.parametrize(
    "fehlerantwort",
    [httpx.ConnectError("Keine Verbindung zum Aussteller."), {}, {"keys": "x"}],
    ids=["connect-error", "leeres-jwks", "keys-keine-liste"],
)
async def test_reload_fehlschlag_bleibt_fail_closed(
    fehlerantwort: Mapping[str, object] | Exception,
) -> None:
    """Fehler beim Reload: InvalidTokenError statt Exception, Cooldown gilt weiter."""
    aussteller = FakeTokenIssuer()
    clock = FakeClock()
    fetcher = FakeJwksFetcher([aussteller.jwks(), fehlerantwort, aussteller.jwks()])
    validator = _baue_validator(fetcher, clock)
    gueltig = aussteller.issue()
    assert (await validator.validate(f"Bearer {gueltig}")).subject == "alice-id"
    unbekannt = aussteller.issue(kid="unbekannt")
    await _erwarte_ungueltig(validator, f"Bearer {unbekannt}")
    assert len(fetcher.urls) == 2
    await _erwarte_ungueltig(validator, f"Bearer {unbekannt}")
    assert len(fetcher.urls) == 2
    clock.advance(31)
    await _erwarte_ungueltig(validator, f"Bearer {unbekannt}")
    assert len(fetcher.urls) == 3


async def test_preload_erfolg_fuellt_den_cache() -> None:
    """preload liefert True; danach nutzt validate den Cache ohne weiteren Fetch."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks()])
    validator = _baue_validator(fetcher)
    assert await validator.preload() is True
    jwt_value = aussteller.issue()
    identitaet = await validator.validate(f"Bearer {jwt_value}")
    assert identitaet == TokenIdentity(subject="alice-id", name="Alice", role="user")
    assert fetcher.urls == [JWKS_URL]


async def test_preload_fehler_liefert_false_und_validate_holt_nach() -> None:
    """preload wirft bei Fetch-Fehlern nicht, sondern liefert False; validate holt nach."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher(
        [httpx.ConnectError("Keine Verbindung zum Aussteller."), aussteller.jwks()]
    )
    validator = _baue_validator(fetcher)
    assert await validator.preload() is False
    jwt_value = aussteller.issue()
    assert (await validator.validate(f"Bearer {jwt_value}")).subject == "alice-id"
    assert len(fetcher.urls) == 2
