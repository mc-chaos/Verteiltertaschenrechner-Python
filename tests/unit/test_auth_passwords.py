#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_passwords.py
# Testing: pytest tests/unit/test_auth_passwords.py
# Frameworks: ruff, pytest
"""Unit-Tests für Passwort-Hashing und -Verifikation (PBKDF2-HMAC-SHA256)."""

from __future__ import annotations

from typing import Any

import pytest


def _passwords() -> Any:
    """Importiert das Passwort-Modul zur Laufzeit; es existiert noch nicht (RED)."""
    from services.frontend.auth import passwords

    return passwords


def test_hash_password_returns_algorithm_prefixed_salted_hash() -> None:
    """Der Hash trägt das PBKDF2-Präfix, entspricht nicht dem Klartext und ist gesalzen."""
    passwords = _passwords()

    first = passwords.hash_password("korrekt-pferd-batterie")
    second = passwords.hash_password("korrekt-pferd-batterie")

    assert isinstance(first, str)
    assert first.startswith("pbkdf2_sha256$600000$")
    assert first != "korrekt-pferd-batterie"
    assert first != second


def test_verify_password_accepts_correct_password() -> None:
    """Das richtige Passwort wird gegen den gespeicherten Hash akzeptiert."""
    passwords = _passwords()
    stored = passwords.hash_password("geheim123")

    assert passwords.verify_password("geheim123", stored) is True


def test_verify_password_rejects_wrong_password() -> None:
    """Ein falsches Passwort wird abgelehnt."""
    passwords = _passwords()
    stored = passwords.hash_password("geheim123")

    assert passwords.verify_password("falsch", stored) is False


@pytest.mark.parametrize(
    "stored",
    [
        "",
        "kein-hash",
        "$argon2id$v=19$m=65536,t=3,p=4$ungueltiger-salt$ungueltiger-hash",
        "$2b$12$abcdefghijklmnopqrstuvABCDEFGHIJKLMNOPQRSTUVWXYZ012345",
    ],
)
def test_verify_password_rejects_empty_or_foreign_hash_without_exception(stored: str) -> None:
    """Leere und fremde Hash-Strings liefern ``False`` statt einer Ausnahme."""
    passwords = _passwords()

    assert passwords.verify_password("geheim123", stored) is False


def test_hash_password_rejects_empty_password() -> None:
    """Ein leeres Passwort ist kein gültiger Hash-Eingang."""
    passwords = _passwords()

    with pytest.raises(ValueError):
        passwords.hash_password("")
