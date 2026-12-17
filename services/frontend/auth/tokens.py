#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/tokens.py
# Testing: pytest tests/unit/test_auth_tokens.py
# Frameworks: ruff, pytest
"""Lokaler RS256-Token-Aussteller des Frontend-Service mit JWKS-Veröffentlichung.

Der Signierschlüssel wird zur Laufzeit erzeugt (oder aus einem nicht
versionierten PEM geladen); veröffentlicht werden ausschließlich die
öffentlichen RSA-Parameter.
"""

from __future__ import annotations

import base64
import hashlib
import json
import time
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

_DEFAULT_ISSUER = "http://frontend:8000"
_DEFAULT_TTL_SECONDS = 60
_KID_LENGTH = 12
_ACCESS_TOKEN_TYPE = "at+jwt"
# Der Prüfpfad bleibt bewusst streng auf at+jwt, auch wenn der Typ bei der
# Ausstellung (etwa in Tests) verändert wird.
_EXPECTED_SUBJECT_TOKEN_TYPE = "at+jwt"


def _base64url(data: bytes) -> str:
    """Kodiert Bytes ohne Padding als Base64url."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


class TokenIssuer:
    """Stellt kurzlebige, audience-gebundene RS256-Tokens aus.

    Eine Instanz hält genau einen Schlüssel; der ``kid`` ist ein gekürzter
    SHA-256-Fingerprint des öffentlichen Schlüssels und damit stabil pro
    Instanz, aber verschieden zwischen Instanzen.
    """

    def __init__(
        self,
        issuer: str = _DEFAULT_ISSUER,
        ttl_seconds: int = _DEFAULT_TTL_SECONDS,
        signing_key_pem: str | bytes | None = None,
    ) -> None:
        """Erzeugt den Aussteller und seinen Signierschlüssel.

        Args:
            issuer: Wert des ``iss``-Claims.
            ttl_seconds: Lebensdauer eines Tokens in Sekunden.
            signing_key_pem: Optionaler RSA-Signierschlüssel als PEM; ohne Angabe
                wird zur Laufzeit ein RSA-2048-Schlüssel erzeugt.

        Raises:
            ValueError: Wenn das PEM keinen RSA-Signierschlüssel enthält.
        """
        self._issuer = issuer
        self._ttl_seconds = ttl_seconds
        self._signing_key = self._load_or_generate(signing_key_pem)
        self._public_key = self._signing_key.public_key()
        self._kid = self._derive_kid(self._public_key)

    @staticmethod
    def _load_or_generate(signing_key_pem: str | bytes | None) -> rsa.RSAPrivateKey:
        """Lädt einen PEM-Schlüssel oder erzeugt einen frischen RSA-2048-Schlüssel."""
        if signing_key_pem is None:
            return rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = (
            signing_key_pem.encode("utf-8") if isinstance(signing_key_pem, str) else signing_key_pem
        )
        loaded = serialization.load_pem_private_key(pem, password=None)
        if not isinstance(loaded, rsa.RSAPrivateKey):
            raise ValueError("Der Signierschlüssel muss ein RSA-Privatschlüssel sein.")
        return loaded

    @staticmethod
    def _derive_kid(public_key: rsa.RSAPublicKey) -> str:
        """Leitet einen stabilen, gekürzten Fingerprint aus dem öffentlichen Schlüssel ab."""
        public_der = public_key.public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return _base64url(hashlib.sha256(public_der).digest())[:_KID_LENGTH]

    @property
    def issuer(self) -> str:
        """Liefert den konfigurierten ``iss``-Wert unverändert."""
        return self._issuer

    @property
    def kid(self) -> str:
        """Liefert die Schlüssel-ID des veröffentlichten Schlüssels."""
        return self._kid

    @property
    def ttl_seconds(self) -> int:
        """Liefert die Lebensdauer neu ausgestellter Tokens in Sekunden."""
        return self._ttl_seconds

    def verify_access_token(self, token: str, *, audience: str) -> dict[str, Any]:
        """Prüft ein Access-Token dieses Ausstellers und liefert seine Claims.

        Signatur, Aussteller, Audience und Ablauf werden geprüft; akzeptiert
        wird ausschließlich ``typ=at+jwt``.

        Args:
            token: Kompaktes JWT.
            audience: Erwarteter ``aud``-Claim.

        Returns:
            Die geprüften Claims.

        Raises:
            jwt.InvalidTokenError: Bei ungültiger Signatur, falschem Aussteller,
                falscher Audience, abgelaufenem Token oder fremdem Token-Typ.
        """
        claims: dict[str, Any] = jwt.decode(
            token,
            self._public_key,
            algorithms=["RS256"],
            audience=audience,
            issuer=self._issuer,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
        if claims.get("typ") != _EXPECTED_SUBJECT_TOKEN_TYPE:
            raise jwt.InvalidTokenError("Unerwarteter Token-Typ im Subjekt-Token.")
        return claims

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Stellt ein signiertes RS256-JWT aus.

        Args:
            subject: Wert des ``sub``-Claims (stabile Nutzer-Identität).
            name: Nicht-autorisierender Anzeigename.
            role: Nicht-autorisierende Rolle.
            audience: Genau ein Empfänger im ``aud``-Claim.
            scope: Optionaler, Leerzeichen-getrennter Scope-String.

        Returns:
            Das kompakte JWT mit ``alg=RS256`` und ``kid`` im Header.
        """
        issued_at = int(time.time())
        payload: dict[str, Any] = {
            "iss": self._issuer,
            "sub": subject,
            "aud": audience,
            "typ": _ACCESS_TOKEN_TYPE,
            "iat": issued_at,
            "exp": issued_at + self._ttl_seconds,
            "name": name,
            "role": role,
        }
        if scope is not None:
            payload["scope"] = scope
        return jwt.encode(
            payload,
            self._signing_key,
            algorithm="RS256",
            headers={"kid": self._kid},
        )

    def jwks(self) -> dict[str, Any]:
        """Liefert die öffentliche JWKS mit genau einem Signaturschlüssel.

        Returns:
            JWK-Set, das ausschließlich ``kty``, ``use``, ``alg``, ``kid``,
            ``n`` und ``e`` enthält.
        """
        public_jwk: dict[str, Any] = json.loads(RSAAlgorithm.to_jwk(self._public_key))
        return {
            "keys": [
                {
                    "kty": "RSA",
                    "use": "sig",
                    "alg": "RS256",
                    "kid": self._kid,
                    "n": public_jwk["n"],
                    "e": public_jwk["e"],
                }
            ]
        }
