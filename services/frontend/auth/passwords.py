#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/passwords.py
# Testing: pytest tests/unit/test_auth_passwords.py
# Frameworks: ruff, pytest
"""Passwort-Hashing und -Verifikation mit der Standardbibliothek.

Verwendet wird PBKDF2-HMAC-SHA256 mit 600 000 Iterationen, einem 16-Byte-Salt
aus :mod:`secrets` und dem Speicherformat
``pbkdf2_sha256$600000$<salt-hex>$<hash-hex>``. Der Vergleich erfolgt
zeitkonstant mit :func:`hmac.compare_digest`.

Argon2id wird nachgezogen, sobald ``argon2-cffi`` als Projektabhängigkeit
verfügbar ist; bis dahin bleibt PBKDF2 der deterministische Ersatz.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

_ALGORITHM = "pbkdf2_sha256"
_ITERATIONS = 600_000
_SALT_BYTES = 16
_HASH_BYTES = 32


def hash_password(password: str) -> str:
    """Hasht ein Passwort mit PBKDF2-HMAC-SHA256 und zufälligem Salt.

    Args:
        password: Klartext-Passwort.

    Returns:
        Gespeicherter Hash-String im Format
        ``pbkdf2_sha256$600000$<salt-hex>$<hash-hex>``.

    Raises:
        ValueError: Wenn das Passwort leer ist.
    """
    if not password:
        raise ValueError("Das Passwort darf nicht leer sein.")
    salt = secrets.token_bytes(_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _ITERATIONS,
        dklen=_HASH_BYTES,
    )
    return f"{_ALGORITHM}${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Prüft ein Passwort gegen einen gespeicherten PBKDF2-Hash.

    Args:
        password: Klartext-Passwort.
        stored: Gespeicherter Hash beliebiger Herkunft.

    Returns:
        ``True`` nur bei Übereinstimmung; leere oder fremde Formate ergeben
        ``False`` statt einer Ausnahme.
    """
    parts = stored.split("$")
    if len(parts) != 4:
        return False
    algorithm, iterations, salt_hex, digest_hex = parts
    if algorithm != _ALGORITHM:
        return False
    try:
        rounds = int(iterations)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    if rounds <= 0 or not salt or not expected:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        rounds,
        dklen=len(expected),
    )
    return hmac.compare_digest(candidate, expected)
