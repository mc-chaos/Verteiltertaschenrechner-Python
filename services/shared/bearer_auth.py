#!/usr/bin/env python3
# Linting: ruff check services/shared/bearer_auth.py
# Testing: pytest tests/unit/test_bearer_auth.py
# Frameworks: ruff, pytest
"""Validierung dienst-interner Bearer-Tokens.

Die Tokens werden vom Frontend als RS256-signierte Access-Tokens
(``typ`` = ``at+jwt``) ausgestellt. Der Validator prüft Signatur, Aussteller,
Empfänger und Pflicht-Claims und liefert daraus eine schlanke Identität für
weiterführende Autorisierungsentscheidungen.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, cast

import httpx
import jwt
from jwt.algorithms import RSAAlgorithm

if TYPE_CHECKING:
    from jwt.algorithms import AllowedPublicKeys

_TOKEN_TYPE = "at+jwt"
_BEARER_PREFIX = "Bearer "
_ALGORITHMS = ["RS256"]
_REQUIRED_CLAIMS = ["exp", "iat", "iss", "aud", "sub"]
_JWKS_TIMEOUT_SECONDS = 1.0


class TokenAuthError(Exception):
    """Basisklasse für alle Fehler der Token-Authentifizierung."""


class InvalidTokenError(TokenAuthError):
    """Das Token fehlt, ist malformed, abgelaufen oder nicht vertrauenswürdig."""


class InsufficientScopeError(TokenAuthError):
    """Dem ansonsten gültigen Token fehlt ein geforderter Scope."""


@dataclass(frozen=True, slots=True)
class TokenIdentity:
    """Geprüfte Identität aus den Claims eines gültigen Access-Tokens.

    Attributes:
        subject: ``sub``-Claim, eindeutige Kennung des Eigentümers.
        name: Anzeigename, ersatzweise das Subjekt.
        role: Rolle des Subjekts, ersatzweise ein leerer String.
        scopes: Menge der mit Leerzeichen getrennten ``scope``-Einträge.
    """

    subject: str
    name: str
    role: str
    scopes: frozenset[str]


class SigningKeyResolver(Protocol):
    """Löst den öffentlichen Signaturschlüssel zu einem ``kid`` auf."""

    def resolve(self, kid: str | None) -> object | None:
        """Liefert den Schlüssel zum ``kid`` oder ``None``, wenn er unbekannt ist.

        Args:
            kid: Schlüssel-ID aus dem Token-Header; kann fehlen.

        Returns:
            Den passenden Signaturschlüssel oder ``None``.
        """
        ...


class StaticKeyResolver:
    """Resolver aus einer festen Zuordnung von ``kid`` zu Signaturschlüssel."""

    def __init__(self, keys: Mapping[str | None, object]) -> None:
        """Speichert die Zuordnung als eigene Kopie.

        Args:
            keys: Zuordnung von Schlüssel-ID zu öffentlichem Schlüssel.
        """
        self._keys: dict[str | None, object] = dict(keys)

    def resolve(self, kid: str | None) -> object | None:
        """Liefert den Schlüssel zum ``kid`` oder ``None``.

        Args:
            kid: Schlüssel-ID aus dem Token-Header; kann fehlen.

        Returns:
            Den passenden Signaturschlüssel oder ``None``.
        """
        return self._keys.get(kid)


class JwksKeyResolver:
    """Lädt öffentliche Signaturschlüssel vom JWKS-Endpunkt eines Ausstellers.

    Die Schlüssel werden im Speicher gehalten. Ist ein ``kid`` unbekannt, wird
    die JWKS genau einmal neu geladen. Netzwerk- und Konfigurationsfehler
    führen zu ``None`` und damit fail-closed zu einer Ablehnung des Tokens.
    """

    def __init__(self, jwks_url: str, *, timeout: float = _JWKS_TIMEOUT_SECONDS) -> None:
        """Speichert URL und Timeout des JWKS-Abrufs.

        Args:
            jwks_url: Vollständige URL des öffentlichen JWKS-Endpunkts.
            timeout: Timeout eines einzelnen Abrufs in Sekunden.
        """
        self._jwks_url = jwks_url
        self._timeout = timeout
        self._keys: dict[str, object] = {}

    def resolve(self, kid: str | None) -> object | None:
        """Liefert den öffentlichen Schlüssel zum ``kid``.

        Args:
            kid: Schlüssel-ID aus dem Token-Header.

        Returns:
            Der Prüfschlüssel oder ``None``, wenn er unbekannt ist oder die
            JWKS nicht geladen werden kann.
        """
        if kid is None:
            return None
        cached = self._keys.get(kid)
        if cached is not None:
            return cached
        try:
            self._reload()
        except Exception:
            # Fail-closed: ein nicht erreichbarer Aussteller macht das Token
            # ungültig, aber nicht den gesamten Dienst unbrauchbar.
            return None
        return self._keys.get(kid)

    def _reload(self) -> None:
        """Lädt die JWKS neu und baut die öffentlichen RSA-Schlüssel auf."""
        response = httpx.get(self._jwks_url, timeout=self._timeout)
        response.raise_for_status()
        payload = cast(dict[str, object], response.json())
        raw_entries = payload.get("keys", [])
        entries = cast(list[object], raw_entries) if isinstance(raw_entries, list) else []
        loaded: dict[str, object] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            jwk = cast(dict[str, object], entry)
            kid = jwk.get("kid")
            if isinstance(kid, str):
                loaded[kid] = RSAAlgorithm.from_jwk(json.dumps(jwk))
        self._keys = loaded


class BearerTokenValidator:
    """Prüft Authorization-Header gegen Signatur, Claims und Scopes."""

    def __init__(self, keys: SigningKeyResolver, *, issuer: str) -> None:
        """Speichert Schlüsselquelle und erwarteten Aussteller.

        Args:
            keys: Auflösung der öffentlichen Signaturschlüssel.
            issuer: Erwarteter ``iss``-Claim.
        """
        self._keys = keys
        self._issuer = issuer

    def validate(
        self,
        authorization: str | None,
        *,
        audience: str,
        required_scope: str | None = None,
    ) -> TokenIdentity:
        """Prüft einen Authorization-Header und liefert die Token-Identität.

        Args:
            authorization: Wert des ``Authorization``-Headers oder ``None``.
            audience: Erwarteter ``aud``-Claim des Empfängers.
            required_scope: Optional geforderter Scope.

        Returns:
            Die geprüfte Identität aus den Claims.

        Raises:
            InvalidTokenError: Wenn der Header fehlt oder das Token ungültig ist.
            InsufficientScopeError: Wenn ``required_scope`` nicht enthalten ist.
        """
        token = self._extract_token(authorization)
        claims = self._decode(token, audience=audience)

        if claims.get("typ") != _TOKEN_TYPE:
            raise InvalidTokenError(
                "Es wird ausschließlich ein Access-Token (typ at+jwt) akzeptiert."
            )
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise InvalidTokenError("Das Token enthält keine Subjekt-Angabe.")

        scopes = _parse_scopes(claims.get("scope"))
        if required_scope is not None and required_scope not in scopes:
            raise InsufficientScopeError(f"Der erforderliche Scope '{required_scope}' fehlt.")

        name = claims.get("name")
        role = claims.get("role")
        return TokenIdentity(
            subject=subject,
            name=name if isinstance(name, str) and name else subject,
            role=role if isinstance(role, str) else "",
            scopes=scopes,
        )

    @staticmethod
    def _extract_token(authorization: str | None) -> str:
        """Liest das Token aus dem Header und prüft das Bearer-Schema.

        Args:
            authorization: Wert des ``Authorization``-Headers oder ``None``.

        Returns:
            Das eigentliche Token ohne Schema-Präfix.

        Raises:
            InvalidTokenError: Wenn der Header fehlt, das Schema falsch oder
                das Token leer ist.
        """
        if not authorization or not authorization.startswith(_BEARER_PREFIX):
            raise InvalidTokenError("Es wird ein Bearer-Token erwartet.")
        token = authorization[len(_BEARER_PREFIX) :].strip()
        if not token:
            raise InvalidTokenError("Das Bearer-Token ist leer.")
        return token

    def _decode(self, token: str, *, audience: str) -> Mapping[str, object]:
        """Löst den Schlüssel auf und prüft Signatur und Pflicht-Claims.

        Args:
            token: Das kompakte JWT.
            audience: Erwarteter ``aud``-Claim.

        Returns:
            Die geprüften Claims.

        Raises:
            InvalidTokenError: Bei unbekanntem ``kid`` oder jeder
                PyJWT-Ausnahme (Signatur, Ablauf, Aussteller, Empfänger).
        """
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("Der Token-Header ist ungültig.") from exc

        kid = cast("str | None", header.get("kid"))
        resolved = self._keys.resolve(kid)
        if resolved is None:
            raise InvalidTokenError("Die Schlüssel-ID des Tokens ist unbekannt.")
        key = cast("AllowedPublicKeys", resolved)

        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=_ALGORITHMS,
                audience=audience,
                issuer=self._issuer,
                options={"require": _REQUIRED_CLAIMS},
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError("Das Token ist ungültig.") from exc
        return cast("Mapping[str, object]", claims)


def _parse_scopes(value: object) -> frozenset[str]:
    """Zerlegt den ``scope``-Claim in eine Menge einzelner Scopes.

    Args:
        value: Rohwert des ``scope``-Claims; fehlt er, ist er ``None``.

    Returns:
        Menge der durch Leerzeichen getrennten Scopes.

    Raises:
        InvalidTokenError: Wenn der Claim vorhanden, aber kein String ist.
    """
    if value is None:
        return frozenset()
    if not isinstance(value, str):
        raise InvalidTokenError("Der scope-Claim muss ein String sein.")
    return frozenset(value.split())
