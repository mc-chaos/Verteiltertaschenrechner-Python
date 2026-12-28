#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_seed.py
# Testing: pytest tests/unit/test_frontend_seed.py
# Frameworks: ruff, pytest, argon2-cffi

"""Unit-Tests für den Startnutzer-Seed des Frontend-BFF (TASK-60).

Geprüft werden seed_users (Reihenfolge admin/user1/user2, Argon2id-Hash,
Überspringen bestehender Konten, Fehlerbehandlung ohne Passwort-Leak, leere
Liste) und ensure_schema_and_seed (Migrationen vor dem Seed, propagierende
Migrationsfehler). Repository und Migrationsverbindung sind benannte Fakes.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from types import TracebackType
from typing import Final

import pytest
from argon2 import PasswordHasher  # pyright: ignore[reportMissingTypeStubs]

from services.frontend.auth.seed import ensure_schema_and_seed, seed_users
from services.frontend.auth.users import UserRecord
from services.frontend.config import SeedAccount

ADM_PW: Final[str] = "adm-pw"
U1_PW: Final[str] = "u1-pw"
U2_PW: Final[str] = "u2-pw"
ALLE_KONTEN: Final[list[SeedAccount]] = [
    SeedAccount(username="admin", password=ADM_PW, role="admin"),
    SeedAccount(username="user1", password=U1_PW, role="user"),
    SeedAccount(username="user2", password=U2_PW, role="user"),
]


class FakeSeedRepo:
    """Benanntes Admin-Repository: protokolliert create und simuliert Konflikte."""

    def __init__(
        self,
        bestehend: Sequence[str] = (),
        fehler_bei: str | None = None,
        ereignisse: list[str] | None = None,
    ) -> None:
        """Initialisiert das Repository mit vorhandenen Namen und Fehlerort."""
        self.anlege_aufrufe: list[tuple[str, str, str]] = []
        self._bestehend = set(bestehend)
        self._fehler_bei = fehler_bei
        self._ereignisse = ereignisse if ereignisse is not None else []

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Protokolliert den Aufruf; bestehende Namen liefern None, Fehlerorte werfen."""
        self.anlege_aufrufe.append((username, password_hash, role))
        self._ereignisse.append(f"create:{username}")
        if username == self._fehler_bei:
            raise RuntimeError("Datenbank nicht erreichbar.")
        if username in self._bestehend:
            return None
        return UserRecord(len(self.anlege_aufrufe), username, role, password_hash, False)

    async def list_all(self) -> list[UserRecord]:
        """Im Seed nicht genutzt."""
        raise AssertionError("list_all darf beim Seed nicht aufgerufen werden.")

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Im Seed nicht genutzt."""
        raise AssertionError("update darf beim Seed nicht aufgerufen werden.")

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """Im Seed nicht genutzt."""
        raise AssertionError("delete darf beim Seed nicht aufgerufen werden.")


class FakeSchemaTransaktion:
    """Benannter Transaktionskontext ohne Seiteneffekte."""

    async def __aenter__(self) -> None:
        """Beginnt die Schein-Transaktion."""

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Beendet die Schein-Transaktion; Ausnahmen werden nicht verschluckt."""
        return False


class FakeSchemaVerbindung:
    """Benannte Migrationsverbindung: protokolliert SQL und wirft auf Wunsch."""

    def __init__(self, fehler_bei: str | None = None, ereignisse: list[str] | None = None) -> None:
        """Initialisiert die Verbindung mit optionalem Fehler-Substring."""
        self.aufrufe: list[str] = []
        self._fehler_bei = fehler_bei
        self._ereignisse = ereignisse if ereignisse is not None else []

    async def fetchval(self, query: str, *args: object) -> object:
        """Keine Historie vorhanden: jede Migration gilt als ausstehend."""
        return None

    async def execute(self, query: str, *args: object) -> object:
        """Protokolliert die SQL und wirft beim konfigurierten Substring."""
        self.aufrufe.append(query)
        if "create table if not exists users" in " ".join(query.lower().split()):
            self._ereignisse.append("migration:users")
        if self._fehler_bei is not None and self._fehler_bei in query:
            raise RuntimeError("Migration fehlgeschlagen.")
        return None

    def transaction(self) -> AbstractAsyncContextManager[None]:
        """Liefert den benannten Transaktionskontext."""
        return FakeSchemaTransaktion()


async def test_seed_users_legt_alle_in_reihenfolge_an() -> None:
    """Fehlende Konten entstehen in der Reihenfolge admin, user1, user2 mit Rolle."""
    repo = FakeSeedRepo()
    neu = await seed_users(repo, ALLE_KONTEN)
    assert neu == ["admin", "user1", "user2"]
    assert [(name, rolle) for name, _, rolle in repo.anlege_aufrufe] == [
        ("admin", "admin"),
        ("user1", "user"),
        ("user2", "user"),
    ]
    hasher = PasswordHasher()
    for (name, hashed, _), konto in zip(repo.anlege_aufrufe, ALLE_KONTEN, strict=True):
        assert hashed.startswith("$argon2id$"), name
        assert hasher.verify(hashed, konto.password) is True


async def test_seed_users_ueberspringt_bestehende() -> None:
    """Bestehende Konten (create liefert None) bleiben unverändert und fehlen im Ergebnis."""
    repo = FakeSeedRepo(bestehend=["user1"])
    neu = await seed_users(repo, ALLE_KONTEN)
    assert neu == ["admin", "user2"]
    assert [name for name, _, _ in repo.anlege_aufrufe] == ["admin", "user1", "user2"]


async def test_seed_users_fehler_loggt_ohne_geheimnisse_und_macht_weiter(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ein Fehler bei einem Konto wird ohne Passwort/Hash geloggt; der Seed läuft weiter."""
    repo = FakeSeedRepo(fehler_bei="user1")
    logger = logging.getLogger("task60-seed-test")
    with caplog.at_level(logging.INFO, logger="task60-seed-test"):
        neu = await seed_users(repo, ALLE_KONTEN, logger=logger)
    assert neu == ["admin", "user2"]
    assert "user1" in caplog.text
    assert U1_PW not in caplog.text
    assert "$argon2id$" not in caplog.text


async def test_seed_users_leere_liste_keine_aktion() -> None:
    """Eine leere Kontenliste löst keinen Repository-Aufruf aus."""
    repo = FakeSeedRepo()
    assert await seed_users(repo, []) == []
    assert repo.anlege_aufrufe == []


async def test_ensure_schema_and_seed_migrationen_vor_seed() -> None:
    """ensure_schema_and_seed wendet zuerst die Migrationen an und seedet danach."""
    ereignisse: list[str] = []
    verbindung = FakeSchemaVerbindung(ereignisse=ereignisse)
    repo = FakeSeedRepo(ereignisse=ereignisse)
    neu = await ensure_schema_and_seed(verbindung, repo, ALLE_KONTEN)
    assert neu == ["admin", "user1", "user2"]
    assert "migration:users" in ereignisse
    assert ereignisse.index("migration:users") < ereignisse.index("create:admin")
    assert any(
        "create table if not exists users" in " ".join(q.lower().split())
        for q in verbindung.aufrufe
    )


async def test_ensure_schema_and_seed_migrationsfehler_propagiert() -> None:
    """Ein Migrationsfehler bricht ab, bevor irgendein Konto angelegt wird."""
    verbindung = FakeSchemaVerbindung(fehler_bei="CREATE TABLE IF NOT EXISTS users")
    repo = FakeSeedRepo()
    with pytest.raises(RuntimeError, match=r"Migration fehlgeschlagen\."):
        await ensure_schema_and_seed(verbindung, repo, ALLE_KONTEN)
    assert repo.anlege_aufrufe == []
