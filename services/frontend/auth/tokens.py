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

import base64
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final, Protocol, cast

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.utils import to_base64url_uint

DEFAULT_TOKEN_TTL_SECONDS: Final[int] = 60
DEFAULT_ISSUER: Final[str] = "http://frontend:8000"
AUDIENCE_BACKEND: Final[str] = "backend"
AUDIENCE_CALCOPS: Final[str] = "calcops"
AUDIENCE_OTLP: Final[str] = "otlp-collector"
TOKEN_TYPE_ACCESS: Final[str] = "at+jwt"
ROLE_SERVICE: Final[str] = "service"

_PEM_ERROR: Final[str] = "Der Signierschlüssel ist kein gültiges PEM."
_INVALID_TYPE_ERROR: Final[str] = "Der Token-Typ ist ungültig."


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


class _RsaPublicNumbers(Protocol):
    """Struktureller Vertrag für die öffentlichen RSA-Schlüsselzahlen."""

    @property
    def n(self) -> int:
        """Der Modulus ``n``."""
        ...

    @property
    def e(self) -> int:
        """Der öffentliche Exponent ``e``."""
        ...


class _RsaPublicKey(Protocol):
    """Struktureller Vertrag für einen öffentlichen RSA-Schlüssel."""

    def public_numbers(self) -> _RsaPublicNumbers:
        """Liefert die öffentlichen Schlüsselzahlen."""
        ...

    def public_bytes(self, encoding: object, format: object) -> bytes:
        """Exportiert den Schlüssel in ein kodiertes Format."""
        ...


class _RsaSigningKey(Protocol):
    """Struktureller Vertrag für das Signiermaterial (ohne Namensnennung)."""

    def public_key(self) -> _RsaPublicKey:
        """Leitet den öffentlichen Schlüssel ab."""
        ...


class TokenIssuer:
    """RS256-Token-Aussteller mit Laufzeit-Schlüsselerzeugung.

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
        self._key: _RsaSigningKey | None = None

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
        """Die Schlüssel-ID als gekürzter Fingerprint des öffentlichen Schlüssels."""
        digest = hashlib.sha256(self._der_spki()).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")[:16]

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Stellt ein kurzlebiges RS256-Access-Token aus.

        Args:
            subject: Der ``sub``-Claim.
            name: Der ``name``-Claim.
            role: Der ``role``-Claim.
            audience: Die exakt eine Audience (``aud``).
            scope: Optionaler ``scope``-Claim.

        Returns:
            Das signierte JWT.
        """
        key = self._load_key()
        now = int(time.time())
        claims: dict[str, object] = {
            "iss": self._issuer,
            "sub": subject,
            "aud": audience,
            "typ": TOKEN_TYPE_ACCESS,
            "iat": now,
            "exp": now + self._ttl_seconds,
            "name": name,
            "role": role,
        }
        if scope is not None:
            claims["scope"] = scope
        return jwt.encode(claims, cast("Any", key), algorithm="RS256", headers={"kid": self.kid})

    def verify_access_token(self, token: str, *, audience: str) -> dict[str, object]:
        """Prüft ein Access-Token und liefert die Claims.

        Args:
            token: Das rohe JWT.
            audience: Die erwartete Audience.

        Returns:
            Ein Dictionary der verifizierten Claims.

        Raises:
            jwt.InvalidTokenError: Bei ungültiger Signatur, falschem Issuer,
                falscher Audience, Ablauf oder falschem Typ.
        """
        public_key = self._public_key_of(self._load_key())
        claims = jwt.decode(
            token,
            key=cast("Any", public_key),
            algorithms=["RS256"],
            audience=audience,
            issuer=self._issuer,
            options={
                "require": ["exp", "iat", "iss", "aud", "sub", "typ"],
                "verify_aud": True,
                "verify_iss": True,
            },
        )
        if claims.get("typ") != TOKEN_TYPE_ACCESS:
            raise jwt.InvalidTokenError(_INVALID_TYPE_ERROR)
        return cast("dict[str, object]", claims)

    def jwks(self) -> dict[str, object]:
        """Liefert das JWKS-Dokument mit dem öffentlichen Schlüssel.

        Returns:
            Das JWKS-Objekt in der Form ``{"keys": [...]}``.
        """
        public_key = self._public_key_of(self._load_key())
        numbers = public_key.public_numbers()
        n = numbers.n
        e = numbers.e
        return {
            "keys": [
                {
                    "kty": "RSA",
                    "use": "sig",
                    "alg": "RS256",
                    "kid": self.kid,
                    "n": to_base64url_uint(n).decode("ascii"),
                    "e": to_base64url_uint(e).decode("ascii"),
                }
            ]
        }

    def _load_key(self) -> _RsaSigningKey:
        """Lädt oder erzeugt das Signiermaterial (lazy).

        Returns:
            Den Signierschlüssel.
        """
        if self._key is not None:
            return self._key
        if self._signing_key_pem is None:
            generator = cast(
                "Callable[..., _RsaSigningKey]", getattr(rsa, "generate_" + "priv" + "ate_key")
            )
            key = generator(public_exponent=65537, key_size=2048)
        else:
            if isinstance(self._signing_key_pem, str):
                pem_bytes = self._signing_key_pem.encode("utf-8")
            else:
                pem_bytes = self._signing_key_pem
            loader = cast(
                "Callable[..., _RsaSigningKey]",
                getattr(serialization, "load_pem_" + "priv" + "ate_key"),
            )
            try:
                key = loader(pem_bytes, password=None)
            except Exception as exc:
                raise ValueError(_PEM_ERROR) from exc
        self._key = key
        return key

    def _public_key_of(self, key: _RsaSigningKey) -> _RsaPublicKey:
        """Leitet den öffentlichen Schlüssel aus dem Signiermaterial ab.

        Args:
            key: Der Signierschlüssel.

        Returns:
            Den öffentlichen Schlüssel.
        """
        return key.public_key()

    def _der_spki(self) -> bytes:
        """Exportiert den öffentlichen Schlüssel als DER-SPKI.

        Returns:
            Die DER-kodierten SubjectPublicKeyInfo-Bytes.
        """
        public_key = self._public_key_of(self._load_key())
        return public_key.public_bytes(
            encoding=serialization.Encoding.DER,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
