#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_passwords.py
# Testing: pytest tests/unit/test_frontend_passwords.py
# Frameworks: ruff, pytest, argon2-cffi

"""Unit-Tests für das Argon2id-Passwort-Hashing des Frontend-BFF (TASK-60).

Geprüft werden die OWASP-Parameter (m=65536, t=3, p=4), zufällige Salze,
korrekte und falsche Verifikation, leere und fremde Hashformate ohne Ausnahme,
die exakte deutsche Meldung bei leerem Passwort sowie der gecachte
Platzhalter-Hash für den Timing-Schutz.
"""

from __future__ import annotations

from typing import Final

import pytest
from argon2 import PasswordHasher  # pyright: ignore[reportMissingTypeStubs]
from argon2.exceptions import VerifyMismatchError  # pyright: ignore[reportMissingTypeStubs]

from services.frontend.auth.passwords import (
    ARGON2_MEMORY_COST_KIB,
    ARGON2_PARALLELISM,
    ARGON2_TIME_COST,
    dummy_password_hash,
    hash_password,
    verify_password,
)

PRUEF_PW: Final[str] = "pw-123"
PARAMETER_BLOCK: Final[str] = "m=65536,t=3,p=4"


def test_hash_password_nutzt_argon2id_mit_owasp_parametern() -> None:
    """Der Hash ist Argon2id mit m=65536, t=3 und p=4."""
    assert ARGON2_MEMORY_COST_KIB == 65536
    assert ARGON2_TIME_COST == 3
    assert ARGON2_PARALLELISM == 4
    hashed = hash_password(PRUEF_PW)
    assert hashed.startswith("$argon2id$")
    assert f"${PARAMETER_BLOCK}$" in hashed
    assert PasswordHasher().verify(hashed, PRUEF_PW) is True


def test_hash_password_zwei_hashes_verschieden() -> None:
    """Zwei Hashes desselben Passworts unterscheiden sich (zufälliges Salt)."""
    assert hash_password(PRUEF_PW) != hash_password(PRUEF_PW)


def test_verify_password_korrekt_und_falsch() -> None:
    """Verifikation trifft das richtige Passwort und lehnt das falsche ab."""
    hashed = hash_password(PRUEF_PW)
    assert verify_password(PRUEF_PW, hashed) is True
    assert verify_password("falsch", hashed) is False


@pytest.mark.parametrize(
    ("eingabe", "gespeichert"),
    [("", "beliebig"), (PRUEF_PW, ""), ("", "")],
    ids=["pw-leer", "hash-leer", "beide-leer"],
)
def test_verify_password_leere_eingaben_false(eingabe: str, gespeichert: str) -> None:
    """Leere Eingaben liefern False ohne Ausnahme."""
    assert verify_password(eingabe, gespeichert) is False


@pytest.mark.parametrize(
    "fremd",
    ["$2b$12$nicht.argon2.hash.wert", "kein-hash-format", "$argon2i$kaputt"],
    ids=["bcrypt", "freitext", "argon2i-kaputt"],
)
def test_verify_password_fremdes_format_false_ohne_ausnahme(fremd: str) -> None:
    """Fremde oder kaputte Hashformate liefern False statt einer Ausnahme."""
    assert verify_password(PRUEF_PW, fremd) is False


def test_hash_password_leer_valueerror_mit_exakter_meldung() -> None:
    """Ein leeres Passwort löst ValueError mit exakter deutscher Meldung aus."""
    with pytest.raises(ValueError) as excinfo:
        hash_password("")
    assert str(excinfo.value) == "Das Passwort darf nicht leer sein."


def test_dummy_password_hash_gueltig_und_gecacht() -> None:
    """Der Platzhalter-Hash ist gültiges Argon2id und wird gecacht."""
    erster = dummy_password_hash()
    zweiter = dummy_password_hash()
    assert erster is zweiter
    assert erster.startswith("$argon2id$")
    assert f"${PARAMETER_BLOCK}$" in erster
    with pytest.raises(VerifyMismatchError):
        PasswordHasher().verify(erster, PRUEF_PW)


def test_verify_password_gegen_dummy_hash_laeuft() -> None:
    """Die Verifikation gegen den Platzhalter-Hash lehnt ab, ohne zu werfen."""
    assert verify_password(PRUEF_PW, dummy_password_hash()) is False
