#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/passwords.py
# Testing: pytest tests/unit/test_auth_passwords.py
# Frameworks: ruff, pytest
"""Passwort-Hashing und -Verifikation mit Argon2id.

Verwendet wird :class:`argon2.PasswordHasher` aus ``argon2-cffi``. Die
Parameter folgen dem OWASP-Richtwert für Argon2id: ``time_cost=3``
(Durchläufe), ``memory_cost=65536`` KiB (64 MiB Speicher) und
``parallelism=4`` (Lanes). Salt und Hash-Länge stammen aus den sicheren
Vorgaben der Bibliothek (16 Byte Salt, 32 Byte Hash).

Gespeichert wird ausschließlich der selbstbeschreibende Argon2id-String
``$argon2id$v=19$m=65536,t=3,p=4$<salt>$<hash>``; Klartext-Passwörter
verlassen die Funktion nie.
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

_TIME_COST = 3
_MEMORY_COST_KIB = 65_536
_PARALLELISM = 4

_HASHER = PasswordHasher(
    time_cost=_TIME_COST,
    memory_cost=_MEMORY_COST_KIB,
    parallelism=_PARALLELISM,
)


def hash_password(password: str) -> str:
    """Hasht ein Passwort mit Argon2id und zufälligem Salt.

    Args:
        password: Klartext-Passwort.

    Returns:
        Gespeicherter Argon2id-Hash-String.

    Raises:
        ValueError: Wenn das Passwort leer ist.
    """
    if not password:
        raise ValueError("Das Passwort darf nicht leer sein.")
    return _HASHER.hash(password)


def verify_password(password: str, stored: str) -> bool:
    """Prüft ein Passwort gegen einen gespeicherten Argon2id-Hash.

    Args:
        password: Klartext-Passwort.
        stored: Gespeicherter Hash beliebiger Herkunft.

    Returns:
        ``True`` nur bei Übereinstimmung; leere oder fremde Formate ergeben
        ``False`` statt einer Ausnahme.
    """
    if not password or not stored:
        return False
    try:
        return _HASHER.verify(stored, password)
    except (Argon2Error, InvalidHashError):
        return False
