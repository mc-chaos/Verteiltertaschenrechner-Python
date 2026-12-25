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
import time
from collections.abc import Callable, Mapping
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
_JWKS_RELOAD_COOLDOWN_SECONDS = 30.0
_MAX_UNKNOWN_KIDS = 256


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

    async def resolve(self, kid: str | None) -> object | None:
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

    async def resolve(self, kid: str | None) -> object | None:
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
    die JWKS höchstens einmal pro Abkühlzeit neu geladen; wiederholte
    unbekannte ``kid``s und Netzwerkfehler lösen innerhalb dieses Fensters
    keinen weiteren Abruf aus. Netzwerk- und Konfigurationsfehler führen zu
    ``None`` und damit fail-closed zu einer Ablehnung des Tokens.
    """

    def __init__(
        self,
        jwks_url: str,
        *,
        timeout: float = _JWKS_TIMEOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Speichert URL, Timeout und die injizierbare Uhr des JWKS-Abrufs.

        Args:
            jwks_url: Vollständige URL des öffentlichen JWKS-Endpunkts.
            timeout: Timeout eines einzelnen Abrufs in Sekunden.
            clock: Zeitquelle in Sekunden; Tests injizieren eine Fake-Uhr.
        """
        self._jwks_url = jwks_url
        self._timeout = timeout
        self._clock = clock
        self._keys: dict[str, object] = {}
        self._last_attempt: float | None = None
        self._unknown_kids: dict[str, float] = {}

    async def resolve(self, kid: str | None) -> object | None:
        """Liefert den öffentlichen Schlüssel zum ``kid``.

        Ein unbekannter ``kid`` löst höchstens einen JWKS-Abruf pro Abkühlzeit
        aus; das Ergebnis wird negativ zwischengespeichert. Nach einem
        erfolgreichen Abruf werden negative Einträge für inzwischen
        vorhandene ``kid``s verworfen, damit Schlüsselrotation sichtbar wird.

        Args:
            kid: Schlüssel-ID aus dem Token-Header.

        Returns:
            Der Prüfschlüssel oder ``None``, wenn er unbekannt ist, die
            Abkühlzeit läuft oder die JWKS nicht geladen werden kann.
        """
        if kid is None:
            return None
        cached = self._keys.get(kid)
        if cached is not None:
            return cached

        now = self._clock()
        if self._is_throttled(kid, now):
            return None
        self._last_attempt = now
        try:
            await self._reload()
        except Exception:
            # Fail-closed: ein nicht erreichbarer Aussteller macht das Token
            # ungültig, aber nicht den gesamten Dienst unbrauchbar.
            self._remember_unknown(kid, now)
            return None

        for stale in [known for known in self._unknown_kids if known in self._keys]:
            del self._unknown_kids[stale]
        key = self._keys.get(kid)
        if key is None:
            self._remember_unknown(kid, now)
        return key

    def _is_throttled(self, kid: str, now: float) -> bool:
        """Prüft, ob ``kid`` innerhalb der Abkühlzeit bereits versucht wurde.

        Args:
            kid: Schlüssel-ID aus dem Token-Header.
            now: Aktueller Zeitpunkt in Sekunden.

        Returns:
            ``True``, wenn weder ein Abruf für ``kid`` noch generell fällig ist.
        """
        seen = self._unknown_kids.get(kid)
        if seen is not None and now - seen < _JWKS_RELOAD_COOLDOWN_SECONDS:
            return True
        return (
            self._last_attempt is not None
            and now - self._last_attempt < _JWKS_RELOAD_COOLDOWN_SECONDS
        )

    def _remember_unknown(self, kid: str, now: float) -> None:
        """Merkt einen erfolglos aufgelösten ``kid`` größenbegrenzt vor.

        Args:
            kid: Schlüssel-ID aus dem Token-Header.
            now: Zeitpunkt des erfolglosen Versuchs in Sekunden.
        """
        if len(self._unknown_kids) >= _MAX_UNKNOWN_KIDS:
            self._prune_unknown(now)
        self._unknown_kids[kid] = now

    def _prune_unknown(self, now: float) -> None:
        """Entfernt abgelaufene negative Einträge und notfalls die ältesten.

        Args:
            now: Aktueller Zeitpunkt in Sekunden.
        """
        for seen_kid, seen in list(self._unknown_kids.items()):
            if now - seen >= _JWKS_RELOAD_COOLDOWN_SECONDS:
                del self._unknown_kids[seen_kid]
        while len(self._unknown_kids) >= _MAX_UNKNOWN_KIDS:
            oldest = min(self._unknown_kids, key=self._unknown_kids.__getitem__)
            del self._unknown_kids[oldest]

    async def preload(self) -> bool:
        """Lädt die JWKS beim Start best-effort vor.

        Ein Fehler verhindert den Start nicht: Die Schlüssel bleiben leer und
        ``resolve`` bleibt fail-closed, bis ein späterer Abruf gelingt.

        Returns:
            ``True``, wenn die JWKS geladen wurde, sonst ``False``.
        """
        try:
            await self._reload()
        except Exception:
            return False
        return True

    async def _reload(self) -> None:
        """Lädt die JWKS asynchron neu und baut die öffentlichen RSA-Schlüssel auf."""
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.get(self._jwks_url)
        if not response.is_success:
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

    async def validate(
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
        claims = await self._decode(token, audience=audience)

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

    async def _decode(self, token: str, *, audience: str) -> Mapping[str, object]:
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
        resolved = await self._keys.resolve(kid)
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
