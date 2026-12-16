#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_users.py
# Testing: pytest tests/unit/test_auth_users.py
# Frameworks: ruff, pytest
"""Unit-Tests für das Nutzer-Repository.

Der Fake-Pool zeichnet SQL und Parameter auf und liefert vorbereitete Zeilen;
ein echter Datenbankzugriff findet nicht statt.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pytest


def _users() -> Any:
    """Importiert das Nutzer-Modul zur Laufzeit; es existiert noch nicht (RED)."""
    from services.frontend.auth import users

    return users


def _row(**overrides: object) -> dict[str, object]:
    """Erzeugt eine ``users``-Zeile für den Fake-Pool.

    Die Datenbankspalte des Primärschlüssels heißt ``id``. Ein Repository darf
    sie per SQL-Alias als ``user_id`` selektieren; der Fake führt beide Namen,
    damit der Test die Abbildung und nicht ein Alias-Detail prüft.
    """
    row: dict[str, object] = {
        "id": 7,
        "user_id": 7,
        "username": "alice",
        "role": "admin",
        "password_hash": "argon2id-hash",
        "disabled": False,
    }
    row.update(overrides)
    return row


class FakeUserPool:
    """asyncpg-ähnlicher Pool-Fake, der Abfragen und Parameter aufzeichnet."""

    def __init__(self, rows: Mapping[str, Mapping[str, object]] | None = None) -> None:
        """Speichert Zeilen nach Suchschlüssel (normalisierter Name oder ID)."""
        self.rows = dict(rows or {})
        self.queries: list[tuple[str, tuple[object, ...]]] = []

    def _lookup(self, args: tuple[object, ...]) -> Mapping[str, object] | None:
        """Liefert die Zeile zum ersten Parameter, sofern vorhanden."""
        if not args:
            return None
        return self.rows.get(str(args[0]))

    def _insert(self, args: tuple[object, ...]) -> Mapping[str, object] | None:
        """Simuliert ``ON CONFLICT (username) DO NOTHING`` für ``INSERT``-Abfragen."""
        if len(args) < 3:
            return None
        username, password_hash, role = str(args[0]), str(args[1]), str(args[2])
        if username in self.rows:
            return None
        user_id = 100 + len(self.rows)
        row: dict[str, object] = {
            "id": user_id,
            "user_id": user_id,
            "username": username,
            "role": role,
            "password_hash": password_hash,
            "disabled": False,
        }
        self.rows[username] = row
        return row

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Zeichnet die Abfrage auf und liefert höchstens eine Zeile."""
        self.queries.append((query, args))
        if "INSERT" in query.upper():
            return self._insert(args)
        return self._lookup(args)

    async def fetch(
        self,
        query: str,
        *args: object,
    ) -> Sequence[Mapping[str, object]]:
        """Zeichnet die Abfrage auf und liefert die Zeile als Sequenz."""
        self.queries.append((query, args))
        row = self._lookup(args)
        return [] if row is None else [row]

    async def fetchval(self, query: str, *args: object) -> object:
        """Zeichnet die Abfrage auf und liefert ``1`` als Ping-Ergebnis."""
        self.queries.append((query, args))
        return 1

    async def execute(self, query: str, *args: object) -> str:
        """Zeichnet schreibende Anweisungen auf."""
        self.queries.append((query, args))
        return "OK"


@pytest.mark.parametrize("raw_username", ["alice", "ALICE", " Alice ", "aLiCe  "])
async def test_get_by_username_normalizes_case_and_whitespace(raw_username: str) -> None:
    """Groß-/Kleinschreibung und Leerzeichen werden vor der Abfrage normalisiert."""
    users = _users()
    pool = FakeUserPool({"alice": _row()})
    repository = users.UserRepository(pool)

    record = await repository.get_by_username(raw_username)

    assert record == users.UserRecord(
        user_id=7,
        username="alice",
        role="admin",
        password_hash="argon2id-hash",
        disabled=False,
    )
    assert pool.queries[0][1] == ("alice",)


async def test_get_by_username_returns_none_for_unknown_user() -> None:
    """Ein nicht vorhandener Nutzername ergibt ``None`` statt einer Ausnahme."""
    users = _users()
    repository = users.UserRepository(FakeUserPool())

    assert await repository.get_by_username("niemand") is None


async def test_get_by_username_maps_disabled_flag() -> None:
    """Die ``disabled``-Spalte wird unverändert in den Datensatz übernommen."""
    users = _users()
    pool = FakeUserPool({"alice": _row(disabled=True)})
    repository = users.UserRepository(pool)

    record = await repository.get_by_username("alice")

    assert record is not None
    assert record.disabled is True


async def test_get_by_id_returns_matching_record() -> None:
    """``get_by_id`` bildet die Zeile über den Primärschlüssel auf ``UserRecord`` ab."""
    users = _users()
    pool = FakeUserPool({"7": _row()})
    repository = users.UserRepository(pool)

    record = await repository.get_by_id(7)

    assert record == users.UserRecord(
        user_id=7,
        username="alice",
        role="admin",
        password_hash="argon2id-hash",
        disabled=False,
    )
    assert pool.queries[0][1] == (7,)


async def test_get_by_id_returns_none_for_unknown_id() -> None:
    """Eine unbekannte ID ergibt ``None``."""
    users = _users()
    repository = users.UserRepository(FakeUserPool())

    assert await repository.get_by_id(999) is None


async def test_create_inserts_user_and_returns_mapped_record() -> None:
    """``create`` legt einen Nutzer an und bildet die RETURNING-Zeile ab."""
    users = _users()
    pool = FakeUserPool()
    repository = users.UserRepository(pool)

    record = await repository.create("bob", "argon2id-hash", "user")

    assert record == users.UserRecord(
        user_id=100,
        username="bob",
        role="user",
        password_hash="argon2id-hash",
        disabled=False,
    )
    query, args = pool.queries[0]
    assert "INSERT" in query.upper()
    # Der Konfliktschutz verhindert das Überschreiben eines vorhandenen Kontos.
    assert "ON CONFLICT" in query.upper()
    assert "DO NOTHING" in query.upper()
    assert "RETURNING" in query.upper()
    assert args == ("bob", "argon2id-hash", "user")


async def test_create_returns_none_for_existing_username_without_overwriting() -> None:
    """Ein doppelter Name ergibt ``None``; der gespeicherte Hash bleibt unverändert."""
    users = _users()
    pool = FakeUserPool({"bob": _row(username="bob", password_hash="alter-hash")})
    repository = users.UserRepository(pool)

    record = await repository.create("bob", "neuer-hash", "admin")

    assert record is None
    stored = pool.rows["bob"]
    assert stored["password_hash"] == "alter-hash"
    assert stored["role"] == "admin"


async def test_create_trims_username() -> None:
    """Der Nutzername wird vor dem Insert von Leerzeichen befreit."""
    users = _users()
    pool = FakeUserPool()
    repository = users.UserRepository(pool)

    await repository.create("  bob  ", "argon2id-hash", "user")

    assert pool.queries[0][1][0] == "bob"
