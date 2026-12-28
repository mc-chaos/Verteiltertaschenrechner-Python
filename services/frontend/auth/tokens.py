#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/tokens.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, pyjwt

"""Lokaler Token-Aussteller des Frontend-BFF.

Das Modul definiert den Token-Vertrag (RS256, ``typ=at+jwt``, genau eine
Audience) und stellt den ``TokenIssuer`` bereit. Der Signierschlüssel wird zur
Laufzeit erzeugt oder aus einem PEM geladen; öffentlich wird ausschließlich die
JWKS veröffentlicht.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Protocol

DEFAULT_TOKEN_TTL_SECONDS: Final[int] = 60
DEFAULT_ISSUER: Final[str] = "http://frontend:8000"
AUDIENCE_BACKEND: Final[str] = "backend"
AUDIENCE_CALCOPS: Final[str] = "calcops"
AUDIENCE_OTLP: Final[str] = "otlp-collector"
TOKEN_TYPE_ACCESS: Final[str] = "at+jwt"
ROLE_SERVICE: Final[str] = "service"

_TASK_MARKER: Final[str] = "TASK-60: noch nicht implementiert"


@dataclass(frozen=True)
class TokenIdentity:
    """Die aus einem Bearer-Token abgeleitete Identität des Aufrufers.

    Attributes:
        subject: Die stabile Subjektkennung (``sub``).
        name: Der Anzeigename (``name``).
        role: Die Rolle (``admin``, ``user`` oder ``service``).
        scope: Optionaler Scope (``scope``).

    Beispiel:
        >>> TokenIdentity(subject="1", name="admin", role="admin")
        TokenIdentity(subject='1', name='admin', role='admin', scope=None)
    """

    subject: str
    name: str
    role: str
    scope: str | None = None


class TokenIssuerProtocol(Protocol):
    """Vertrag des lokalen JWKS-basierten Token-Ausstellers."""

    @property
    def issuer(self) -> str:
        """Der stabile ``iss``-Claim des Ausstellers."""
        ...

    @property
    def kid(self) -> str:
        """Die Schlüssel-ID des aktiven Schlüssels."""
        ...

    @property
    def ttl_seconds(self) -> int:
        """Die Lebensdauer der ausgestellten Tokens in Sekunden."""
        ...

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Stellt ein kurzlebiges Access-Token aus.

        Args:
            subject: Der ``sub``-Claim.
            name: Der ``name``-Claim.
            role: Der ``role``-Claim.
            audience: Die exakt eine Audience (``aud``).
            scope: Optionaler ``scope``-Claim.

        Returns:
            Das signierte JWT.
        """
        ...

    def verify_access_token(self, token: str, *, audience: str) -> dict[str, object]:
        """Prüft ein Access-Token und liefert die Claims.

        Args:
            token: Das rohe JWT.
            audience: Die erwartete Audience.

        Returns:
            Ein Dictionary der verifizierten Claims.
        """
        ...

    def jwks(self) -> dict[str, object]:
        """Liefert das JWKS-Dokument mit den öffentlichen Schlüsseln.

        Returns:
            Das JWKS-Objekt in der Form ``{"keys": []}``.
        """
        ...


class TokenIssuer:
    """RS256-Token-Aussteller mit Laufzeit-Schlüsselerzeugung (Gerüst).

    Wird kein Signiermaterial übergeben, erzeugt der Aussteller zur Laufzeit
    einen RSA-2048-Schlüssel; ein geladener Schlüssel wird nie veröffentlicht.
    """

    def __init__(
        self,
        issuer: str = DEFAULT_ISSUER,
        ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS,
        signing_key_pem: str | bytes | None = None,
    ) -> None:
        """Initialisiert den Aussteller mit Issuer, TTL und Signiermaterial.

        Args:
            issuer: Der stabile ``iss``-Claim.
            ttl_seconds: Die Lebensdauer der Tokens in Sekunden.
            signing_key_pem: Optionales geladenes Signiermaterial (PEM). Ohne
                Angabe wird zur Laufzeit ein RSA-2048-Schlüssel erzeugt.
        """
        self._issuer = issuer
        self._ttl_seconds = ttl_seconds
        self._signing_key_pem = signing_key_pem

    @property
    def issuer(self) -> str:
        """Der stabile ``iss``-Claim des Ausstellers."""
        return self._issuer

    @property
    def ttl_seconds(self) -> int:
        """Die Lebensdauer der ausgestellten Tokens in Sekunden."""
        return self._ttl_seconds

    @property
    def kid(self) -> str:
        """Die Schlüssel-ID des aktiven Schlüssels (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Gerüst: stellt ein kurzlebiges Access-Token aus (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    def verify_access_token(self, token: str, *, audience: str) -> dict[str, object]:
        """Gerüst: prüft ein Access-Token (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)

    def jwks(self) -> dict[str, object]:
        """Gerüst: veröffentlicht die JWKS (noch offen)."""
        raise NotImplementedError(_TASK_MARKER)
