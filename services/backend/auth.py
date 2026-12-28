#!/usr/bin/env python3
# Linting: ruff check services/backend/auth.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Authentifizierung und Autorisierung des Backends.

Das Modul definiert den Validierungsvertrag sowie die Identitäts- und
Fehlertypen, auf die der gRPC-Servicer abbildet. Der produktive
``JwksAuthValidator`` prüft dienst-interne Bearer-Tokens selbst gegen eine
JWKS (fail-closed); ``FailClosedAuthValidator`` bleibt als explizit
injizierbare Test- und Notfallklasse bestehen.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, Protocol, cast

import httpx
import jwt

DEFAULT_AUTH_JWKS_URL: Final[str] = "http://frontend:8000/auth/jwks"
DEFAULT_AUTH_ISSUER: Final[str] = "http://frontend:8000"
JWKS_RELOAD_COOLDOWN_SECONDS: Final[float] = 30.0
JWKS_FETCH_TIMEOUT_SECONDS: Final[float] = 1.0
ALLOWED_ROLES: Final[frozenset[str]] = frozenset({"admin", "user"})

_BEARER_FEHLER: Final[str] = "Das Bearer-Token fehlt oder ist ungültig."
_ROLLEN_FEHLER: Final[str] = "Die Rolle des Bearer-Tokens ist für diesen Dienst nicht berechtigt."
_JWKS_FORMAT_FEHLER: Final[str] = "Die JWKS-Antwort hat ein ungültiges Format."


@dataclass(frozen=True)
class TokenIdentity:
    """Die aus einem Bearer-Token abgeleitete Identität des Aufrufers.

    Attributes:
        subject: Die stabile Subjektkennung (``sub``) des Tokens.
        name: Der Anzeigename des Aufrufers.
        role: Die Rolle des Aufrufers; erlaubt sind ``admin`` und ``user``.

    Beispiel:
        >>> TokenIdentity(subject="u1", name="Alice")
        TokenIdentity(subject='u1', name='Alice', role='user')
    """

    subject: str
    name: str
    role: str = "user"


class InvalidTokenError(Exception):
    """Signalisiert ein fehlendes, abgelaufenes oder ungültiges Token."""


class PermissionDeniedError(Exception):
    """Signalisiert eine unzureichende Rolle des Aufrufers."""


class AuthValidatorProtocol(Protocol):
    """Vertrag für die Validierung des ``authorization``-Headers."""

    async def validate(
        self, authorization: str | None, *, audience: str = "backend"
    ) -> TokenIdentity:
        """Validiert ein Bearer-Token und liefert die zugehörige Identität.

        Args:
            authorization: Der Wert des ``authorization``-Metadata-Eintrags
                oder ``None``, wenn er fehlt.
            audience: Die erwartete Audience des Tokens.

        Returns:
            Die geprüfte ``TokenIdentity``.

        Raises:
            InvalidTokenError: Wenn das Token fehlt oder ungültig ist.
            PermissionDeniedError: Wenn die Rolle nicht zugelassen ist.
        """
        ...


class FailClosedAuthValidator:
    """Fail-Closed-Platzhalter der Authentifizierung bis TASK-59 (JWKS).

    Der Validator ist absichtlich fail-closed: Jede Anfrage wird abgelehnt,
    bis die JWKS-Prüfung (TASK-59) die Validierung übernimmt. Der Aufruf von
    ``validate`` wirft daher immer einen ``InvalidTokenError`` mit der
    deutschen Meldung ``Der Authentifizierungs-Validator ist nicht
    konfiguriert.``.

    Beispiel:
        >>> validator = FailClosedAuthValidator()
    """

    async def validate(
        self, authorization: str | None, *, audience: str = "backend"
    ) -> TokenIdentity:
        """Lehnt jede Anfrage ab, bis der JWKS-Validator (TASK-59) folgt.

        Args:
            authorization: Der Wert des ``authorization``-Metadata-Eintrags
                oder ``None``, wenn er fehlt.
            audience: Die erwartete Audience des Tokens.

        Returns:
            Niemals; die Methode wirft immer.

        Raises:
            InvalidTokenError: Immer, mit der Meldung
                ``Der Authentifizierungs-Validator ist nicht konfiguriert.``.
        """
        raise InvalidTokenError("Der Authentifizierungs-Validator ist nicht konfiguriert.")


class JwksFetcher(Protocol):
    """Vertrag für den Abruf eines JWKS-Dokuments von einer URL."""

    async def fetch(self, url: str) -> Mapping[str, object]:
        """Lädt das JWKS-Dokument von ``url`` und liefert es als Mapping.

        Args:
            url: Die vollständige URL des JWKS-Endpunkts.

        Returns:
            Das geparste JWKS-Dokument; erwartet wird ``{"keys": [...]}``.

        Raises:
            ValueError: Wenn die Antwort kein gültiges JWKS ist.
        """
        ...


def _pruefe_jwks_antwort(document: object) -> Mapping[str, object]:
    """Validiert die JWKS-Antwort auf oberster Ebene.

    Gefordert wird ein Mapping mit einer ``keys``-Liste, deren Einträge
    Mappings mit einem nicht-leeren String-``kid`` sind. Jede Abweichung
    wirft einen ``ValueError`` mit deutscher Meldung.

    Args:
        document: Die rohe, bereits geparste JSON-Antwort.

    Returns:
        Das als Mapping typisierte JWKS-Dokument.

    Raises:
        ValueError: Wenn die Antwort kein gültiges JWKS ist.
    """
    if not isinstance(document, Mapping):
        raise ValueError(_JWKS_FORMAT_FEHLER)
    rohdaten = cast("Mapping[str, object]", document)
    roh_keys = rohdaten.get("keys")
    if not isinstance(roh_keys, list):
        raise ValueError(_JWKS_FORMAT_FEHLER)
    for roh in cast("list[object]", roh_keys):
        if not isinstance(roh, Mapping):
            raise ValueError(_JWKS_FORMAT_FEHLER)
        eintrag = cast("Mapping[str, object]", roh)
        kid = eintrag.get("kid")
        if not isinstance(kid, str) or not kid:
            raise ValueError(_JWKS_FORMAT_FEHLER)
    return rohdaten


def _baue_schluessel(document: object) -> dict[str, jwt.PyJWK]:
    """Baut die kid→Schlüssel-Zuordnung aus einem JWKS-Dokument.

    Nur RSA-Einträge (``kty == "RSA"``) werden übernommen; der öffentliche
    Schlüssel entsteht über PyJWT. Ein leeres oder unbrauchbares Dokument
    wirft einen ``ValueError`` (fail-closed).

    Args:
        document: Die rohe JWKS-Antwort als Mapping.

    Returns:
        Mapping von ``kid`` auf den PyJWT-Schlüssel.

    Raises:
        ValueError: Wenn das Dokument kein nutzbares JWKS enthält.
    """
    rohdaten = _pruefe_jwks_antwort(document)
    roh_keys = rohdaten.get("keys")
    if not isinstance(roh_keys, list):
        raise ValueError(_JWKS_FORMAT_FEHLER)
    schluessel: dict[str, jwt.PyJWK] = {}
    for roh in cast("list[object]", roh_keys):
        if not isinstance(roh, Mapping):
            raise ValueError(_JWKS_FORMAT_FEHLER)
        eintrag = cast("Mapping[str, object]", roh)
        if eintrag.get("kty") != "RSA":
            raise ValueError(_JWKS_FORMAT_FEHLER)
        kid = eintrag.get("kid")
        schluessel[cast("str", kid)] = jwt.PyJWK.from_dict(
            cast("dict[str, Any]", dict(eintrag)),
            algorithm="RS256",
        )
    if not schluessel:
        raise ValueError(_JWKS_FORMAT_FEHLER)
    return schluessel


class HttpJwksFetcher:
    """Lädt JWKS-Dokumente per HTTP (GET) über ``httpx``.

    Der Fetcher fragt die JWKS-URL mit ``httpx.AsyncClient`` ab, erzwingt
    über ``raise_for_status()`` einen Fehler bei Nicht-2xx-Antworten und
    prüft, dass die JSON-Antwort ein Mapping mit einer ``keys``-Liste ist.
    Ungültige Antworten werden nicht als gültiges JWKS durchgereicht.

    Attributes:
        _timeout: Das Zeitlimit des ``httpx.AsyncClient`` in Sekunden.

    Beispiel:
        >>> fetcher = HttpJwksFetcher(timeout=1.0)
    """

    def __init__(self, *, timeout: float = JWKS_FETCH_TIMEOUT_SECONDS) -> None:
        """Initialisiert den Fetcher mit einem Timeout.

        Args:
            timeout: Das Zeitlimit für den Abruf in Sekunden.
        """
        self._timeout = timeout

    async def fetch(self, url: str) -> Mapping[str, object]:
        """Lädt das JWKS-Dokument von ``url`` per ``httpx.AsyncClient``.

        Args:
            url: Die vollständige URL des JWKS-Endpunkts.

        Returns:
            Das geparste und validierte JWKS-Dokument als Mapping.

        Raises:
            ValueError: Wenn die Antwort kein gültiges JWKS ist.
        """
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.get(url)
            response.raise_for_status()
            daten: object = response.json()
        return _pruefe_jwks_antwort(daten)


def _extrahiere_bearer_jwt(authorization: str | None) -> str:
    """Löst das rohe JWT aus dem ``authorization``-Header.

    Args:
        authorization: Der Wert des ``authorization``-Metadata-Eintrags

    Returns:
        Das rohe JWT ohne ``Bearer ``-Präfix (gekürzt um Leerraum).

    Raises:
        InvalidTokenError: Wenn der Wert fehlt, kein ``Bearer ``-Präfix oder
            ein leeres Token trägt.
    """
    if not isinstance(authorization, str):
        raise InvalidTokenError(_BEARER_FEHLER)
    if not authorization.startswith("Bearer "):
        raise InvalidTokenError(_BEARER_FEHLER)
    raw_jwt = authorization.removeprefix("Bearer ").strip()
    if not raw_jwt:
        raise InvalidTokenError(_BEARER_FEHLER)
    return raw_jwt


def _baue_identitaet(claims: dict[str, Any], audience: str) -> TokenIdentity:
    """Baut die ``TokenIdentity`` aus den streng geprüften Claims.

    Args:
        claims: Die entschlüsselten und verifizierten Claims.
        audience: Die erwartete Audience des Tokens.

    Returns:
        Die ``TokenIdentity`` mit ``subject``, ``name`` und ``role``.

    Raises:
        InvalidTokenError: Wenn ``typ``, ``aud`` oder ``sub`` unzulässig sind.
        PermissionDeniedError: Wenn die Rolle nicht in ``ALLOWED_ROLES`` liegt.
    """
    if claims.get("typ") != "at+jwt":
        raise InvalidTokenError(_BEARER_FEHLER)
    aud = claims.get("aud")
    if not isinstance(aud, str) or aud != audience:
        raise InvalidTokenError(_BEARER_FEHLER)
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise InvalidTokenError(_BEARER_FEHLER)
    name_claim = claims.get("name")
    name = name_claim if isinstance(name_claim, str) and name_claim else sub
    role_claim = claims.get("role")
    if not isinstance(role_claim, str) or not role_claim or role_claim not in ALLOWED_ROLES:
        raise PermissionDeniedError(_ROLLEN_FEHLER)
    return TokenIdentity(subject=sub, name=name, role=role_claim)


class JwksAuthValidator:
    """Prüft dienst-interne Bearer-Tokens selbst gegen eine JWKS (fail-closed).

    Der Validator verifiziert RS256-signierte Access-Tokens mit ``typ=at+jwt``
    und genau einer Audience. Der öffentliche Schlüssel wird über eine JWKS
    bezogen und nach ``kid`` gecacht; bei unbekanntem ``kid`` wird höchstens
    einmal innerhalb von ``reload_cooldown_seconds`` nachgeladen. Jeder
    Prüf- oder Abruffehler führt zu einer fail-closed-Ablehnung.

    Attributes:
        _jwks_url: Die URL des JWKS-Endpunkts.
        _issuer: Der erwartete ``iss``-Claim.
        _fetcher: Die JWKS-Abrufquelle; Standard ``HttpJwksFetcher()``.
        _clock: Monotone Zeitquelle für das Reload-Cooldown.
        _reload_cooldown_seconds: Cooldown zwischen JWKS-Reloads.
        _keys: Gecachte kid→Schlüssel-Zuordnung; ``None`` vor dem ersten Laden.
        _last_reload: Zeitpunkt des letzten (Fehl-)Reloads für das Cooldown.
    """

    def __init__(
        self,
        jwks_url: str,
        issuer: str,
        *,
        fetcher: JwksFetcher | None = None,
        clock: Callable[[], float] = time.monotonic,
        reload_cooldown_seconds: float = JWKS_RELOAD_COOLDOWN_SECONDS,
    ) -> None:
        """Initialisiert den Validator mit JWKS-URL, Issuer und Abrufquelle.

        Args:
            jwks_url: Die URL des JWKS-Endpunkts.
            issuer: Der erwartete ``iss``-Claim.
            fetcher: Optional injizierbare JWKS-Abrufquelle; Standard ist ein
                ``HttpJwksFetcher``.
            clock: Optionale monotone Zeitquelle für das Reload-Cooldown.
            reload_cooldown_seconds: Cooldown zwischen JWKS-Reloads in
                Sekunden.
        """
        self._jwks_url = jwks_url
        self._issuer = issuer
        self._fetcher = fetcher or HttpJwksFetcher()
        self._clock = clock
        self._reload_cooldown_seconds = reload_cooldown_seconds
        self._keys: dict[str, jwt.PyJWK] | None = None
        self._last_reload: float | None = None

    async def validate(
        self, authorization: str | None, *, audience: str = "backend"
    ) -> TokenIdentity:
        """Validiert ein Bearer-Token gegen die JWKS und liefert die Identität.

        Der Wert ``authorization`` muss mit ``"Bearer "`` beginnen und danach
        ein nicht-leeres Token enthalten, sonst wird ``InvalidTokenError`` mit
        der Meldung ``Das Bearer-Token fehlt oder ist ungültig.`` geworfen.
        Der JWT-Header muss ``alg == "RS256"`` und ``kid`` als nicht-leeren
        String tragen; die Signatur wird über den JWKS-Schlüssel zum ``kid``
        geprüft (``{"keys": [{"kty": "RSA", "kid": ..., "n": ..., "e": ...}]}``).

        Pflicht-Claims sind ``exp``, ``iat``, ``iss``, ``aud``, ``sub`` und
        ``typ``; es gilt ``iss == issuer``, ``aud`` muss genau ein String
        gleich ``audience`` sein (Listen und fremde Audiences werden
        abgelehnt), ``typ == "at+jwt"`` und ``sub`` muss ein nicht-leerer
        String sein.

        ``name`` ist der nicht-leere String aus dem ``name``-Claim oder
        alternativ ``sub``; ``role`` ist der Rollen-String aus dem Claim und
        muss in ``ALLOWED_ROLES`` liegen, sonst ``PermissionDeniedError`` mit
        ``Die Rolle des Bearer-Tokens ist für diesen Dienst nicht berechtigt.``.

        Args:
            authorization: Der Wert des ``authorization``-Metadata-Eintrags
                oder ``None``, wenn er fehlt.
            audience: Die erwartete Audience des Tokens.

        Returns:
            Die geprüfte ``TokenIdentity``.

        Raises:
            InvalidTokenError: Wenn das Token fehlt oder ungültig ist.
            PermissionDeniedError: Wenn die Rolle nicht zugelassen ist.
        """
        raw_jwt = _extrahiere_bearer_jwt(authorization)
        try:
            header = jwt.get_unverified_header(raw_jwt)
        except Exception:
            raise InvalidTokenError(_BEARER_FEHLER) from None
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
            raise InvalidTokenError(_BEARER_FEHLER)
        public_key = await self._hole_schluessel(kid)
        try:
            claims = jwt.decode(
                raw_jwt,
                key=public_key,
                algorithms=["RS256"],
                audience=audience,
                issuer=self._issuer,
                options={
                    "require": ["exp", "iat", "iss", "aud", "sub", "typ"],
                    "verify_aud": True,
                    "verify_iss": True,
                },
            )
        except Exception:
            raise InvalidTokenError(_BEARER_FEHLER) from None
        return _baue_identitaet(claims, audience)

    async def preload(self) -> bool:
        """Lädt das JWKS best-effort vorab.

        Returns:
            ``True`` bei Erfolg, ``False`` bei Fehler; die Methode wirft nicht.
        """
        if self._keys is not None:
            return True
        try:
            self._keys = await self._fetch_keys()
        except Exception:
            return False
        return True

    async def _fetch_keys(self) -> dict[str, jwt.PyJWK]:
        """Ruft das JWKS ab und parst es; Fehler werden fail-closed abgebildet.

        Returns:
            Die kid→Schlüssel-Zuordnung des geladenen JWKS.

        Raises:
            InvalidTokenError: Bei Abruf- oder Parsefehlern, ohne Interna.
        """
        try:
            rohdaten = await self._fetcher.fetch(self._jwks_url)
            return _baue_schluessel(rohdaten)
        except Exception:
            raise InvalidTokenError(_BEARER_FEHLER) from None

    async def _hole_schluessel(self, kid: str) -> jwt.PyJWK:
        """Liefert den JWKS-Schlüssel zum ``kid``; lädt bei Bedarf nach.

        Args:
            kid: Die Schlüssel-ID aus dem JWT-Header.

        Returns:
            Der PyJWT-Schlüssel für ``kid``.

        Raises:
            InvalidTokenError: Wenn kein Schlüssel verfügbar ist oder der
                Abruf fehlschlägt.
        """
        if self._keys is None:
            try:
                self._keys = await self._fetch_keys()
            except InvalidTokenError:
                self._last_reload = self._clock()
                raise
        public_key = self._keys.get(kid)
        if public_key is not None:
            return public_key
        jetzt = self._clock()
        letzte = self._last_reload
        if letzte is None or (jetzt - letzte) >= self._reload_cooldown_seconds:
            self._last_reload = jetzt
            self._keys = await self._fetch_keys()
        public_key = self._keys.get(kid)
        if public_key is None:
            raise InvalidTokenError(_BEARER_FEHLER)
        return public_key
