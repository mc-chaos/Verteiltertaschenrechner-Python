#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_users.py
# Testing: pytest tests/unit/test_auth_users.py
# Frameworks: ruff, pytest
"""Unit-Tests für das Nutzer-Repository.

Der Fake-Pool zeichnet SQL und Parameter auf und liefert vorbereitete Zeilen;
ein echter Datenbankzugriff findet nicht statt.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

import pytest
from opentelemetry.sdk.trace import TracerProvider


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


@pytest.mark.parametrize("injected", ["admin' OR '1'='1", "'; DROP TABLE users; --"])
async def test_get_by_username_passes_injection_as_parameter(injected: str) -> None:
    """SQL-Injection-artige Namen gehen als Parameter, nie als Abfragetext an die DB."""
    users = _users()
    pool = FakeUserPool()
    repository = users.UserRepository(pool)

    assert await repository.get_by_username(injected) is None

    query, args = pool.queries[0]
    assert injected not in query
    assert args == (injected.strip().lower(),)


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


_TRACEPARENT_COMMENT = re.compile(
    r"^/\*traceparent='00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})'\*/ "
)


async def test_user_queries_carry_traceparent_of_active_request_span() -> None:
    """Nutzer-SQL nennt den eingehenden Trace per SQLCommenter; ohne Span nicht."""
    users = _users()
    pool = FakeUserPool({"alice": _row(), "7": _row()})
    repository = users.UserRepository(pool)
    provider = TracerProvider()
    tracer = provider.get_tracer("test")
    try:
        with tracer.start_as_current_span("eingehender-request") as span:
            expected_trace_id = format(span.get_span_context().trace_id, "032x")
            await repository.get_by_username("alice")
            await repository.get_by_id(7)
    finally:
        provider.shutdown()

    assert len(pool.queries) == 2
    for query, _ in pool.queries:
        match = _TRACEPARENT_COMMENT.match(query)
        assert match is not None, query
        assert match.group(1) == expected_trace_id

    await repository.get_by_id(7)
    query_without_span, _ = pool.queries[-1]
    assert not query_without_span.startswith("/*traceparent=")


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


async def test_create_stores_username_canonically_lowercased() -> None:
    """Der Nutzername wird kanonisch (kleingeschrieben) gespeichert."""
    users = _users()
    pool = FakeUserPool()
    repository = users.UserRepository(pool)

    record = await repository.create("  Admin  ", "argon2id-hash", "user")

    assert pool.queries[0][1] == ("admin", "argon2id-hash", "user")
    assert record is not None
    assert record.username == "admin"
    assert "admin" in pool.rows


async def test_create_rejects_case_variant_duplicate() -> None:
    """Ein Name, der sich nur in der Schreibweise unterscheidet, ist ein Konflikt.

    Der Admin-Endpunkt bildet ``None`` auf ``409`` ab (siehe
    ``test_admin_users_api``); hier wird der Konflikt selbst geprüft.
    """
    users = _users()
    pool = FakeUserPool({"admin": _row(username="admin", password_hash="alter-hash")})
    repository = users.UserRepository(pool)

    record = await repository.create("Admin", "neuer-hash", "user")

    assert record is None
    assert list(pool.rows) == ["admin"]
    assert pool.rows["admin"]["password_hash"] == "alter-hash"


# ---------------------------------------------------------------------------
# Admin-Verwaltung: list_all, update, delete
# ---------------------------------------------------------------------------

_WHERE_ID = re.compile(r"WHERE\s+id\s*=\s*\$(\d+)", re.IGNORECASE)
_SET_ASSIGNMENT = re.compile(r"(\w+)\s*=\s*(?:COALESCE\(\s*)?\$(\d+)", re.IGNORECASE)


def _db_row(
    user_id: int,
    *,
    username: str = "alice",
    role: str = "admin",
    password_hash: str = "argon2id-hash",
    disabled: bool = False,
) -> dict[str, object]:
    """Erzeugt eine ``users``-Zeile mit konsistenter ID in beiden Spaltennamen."""
    return {
        "id": user_id,
        "user_id": user_id,
        "username": username,
        "role": role,
        "password_hash": password_hash,
        "disabled": disabled,
    }


class FakeAdminUserPool:
    """asyncpg-ähnlicher Pool, der SELECT/UPDATE/DELETE anhand des SQL emuliert.

    Die Emulation liest Spalten und Platzhalter aus der Abfrage, damit die Tests
    die Abbildung prüfen und nicht eine bestimmte Reihenfolge der Parameter.
    """

    def __init__(self, rows: Sequence[Mapping[str, object]] | None = None) -> None:
        """Kopiert die Zeilen und initialisiert das Abfrageprotokoll."""
        self.rows: list[dict[str, object]] = [dict(row) for row in (rows or [])]
        self.queries: list[tuple[str, tuple[object, ...]]] = []

    def _row_by_id(self, user_id: int) -> dict[str, object] | None:
        """Liefert die Zeile zur ID (``id`` oder ``user_id``)."""
        for row in self.rows:
            if row.get("id") == user_id or row.get("user_id") == user_id:
                return row
        return None

    def _id_argument(self, query: str, args: tuple[object, ...]) -> int:
        """Liest den Wert des ``WHERE id = $n``-Platzhalters."""
        match = _WHERE_ID.search(query)
        if match is None:
            return -1
        index = int(match.group(1)) - 1
        if index >= len(args):
            return -1
        value = args[index]
        return value if isinstance(value, int) else -1

    def _apply_update(
        self,
        query: str,
        args: tuple[object, ...],
    ) -> Mapping[str, object] | None:
        """Wendet die SET-Zuweisungen auf die Zielzeile an."""
        row = self._row_by_id(self._id_argument(query, args))
        if row is None:
            return None
        match = re.search(r"SET(.*?)WHERE", query, re.IGNORECASE | re.DOTALL)
        set_clause = match.group(1) if match is not None else ""
        for column, index in _SET_ASSIGNMENT.findall(set_clause):
            value = args[int(index) - 1]
            if value is not None:
                row[column.lower()] = value
        return dict(row)

    def _apply_delete(
        self,
        query: str,
        args: tuple[object, ...],
    ) -> Mapping[str, object] | None:
        """Entfernt die Zielzeile und liefert sie zurück."""
        row = self._row_by_id(self._id_argument(query, args))
        if row is None:
            return None
        self.rows.remove(row)
        return dict(row)

    async def fetchrow(self, query: str, *args: object) -> Mapping[str, object] | None:
        """Emuliert eine Einzelzeilen-Abfrage."""
        self.queries.append((query, args))
        upper = query.upper()
        if "UPDATE" in upper:
            return self._apply_update(query, args)
        if "DELETE" in upper:
            return self._apply_delete(query, args)
        if "SELECT" in upper:
            row = self._row_by_id(self._id_argument(query, args))
            return None if row is None else dict(row)
        return None

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Emuliert eine Mehrzeilen-Abfrage (Liste aller Nutzer)."""
        self.queries.append((query, args))
        if "WHERE" in query.upper():
            row = self._row_by_id(self._id_argument(query, args))
            return [] if row is None else [dict(row)]
        return [dict(row) for row in self.rows]

    async def fetchval(self, query: str, *args: object) -> object:
        """Emuliert eine Einzelwert-Abfrage."""
        self.queries.append((query, args))
        if "DELETE" in query.upper():
            return 1 if self._apply_delete(query, args) is not None else 0
        if "COUNT" in query.upper():
            return len(self.rows)
        return 1

    async def execute(self, query: str, *args: object) -> str:
        """Emuliert eine schreibende Anweisung samt betroffener Zeilen."""
        self.queries.append((query, args))
        upper = query.upper()
        if "UPDATE" in upper:
            updated = self._apply_update(query, args)
            return "UPDATE 1" if updated is not None else "UPDATE 0"
        if "DELETE" in upper:
            deleted = self._apply_delete(query, args)
            return "DELETE 1" if deleted is not None else "DELETE 0"
        return "OK"


async def test_list_all_maps_every_row_to_record() -> None:
    """``list_all`` liefert alle Nutzer als ``UserRecord``-Liste."""
    users = _users()
    pool = FakeAdminUserPool(
        [
            _db_row(7, username="alice", role="admin"),
            _db_row(8, username="bob", role="user", disabled=True),
        ]
    )
    repository = users.UserRepository(pool)

    records = await repository.list_all()

    assert sorted(records, key=lambda record: record.user_id) == [
        users.UserRecord(
            user_id=7,
            username="alice",
            role="admin",
            password_hash="argon2id-hash",
            disabled=False,
        ),
        users.UserRecord(
            user_id=8,
            username="bob",
            role="user",
            password_hash="argon2id-hash",
            disabled=True,
        ),
    ]


async def test_list_all_returns_empty_list_without_rows() -> None:
    """Ohne Nutzer liefert ``list_all`` eine leere Liste."""
    users = _users()
    repository = users.UserRepository(FakeAdminUserPool())

    assert await repository.list_all() == []


async def test_update_changes_all_given_fields() -> None:
    """``update`` übernimmt Rolle, Status und Hash und liefert den Datensatz."""
    users = _users()
    pool = FakeAdminUserPool([_db_row(7)])
    repository = users.UserRepository(pool)

    record = await repository.update(
        7,
        role="user",
        disabled=True,
        password_hash="neuer-hash",
    )

    assert record == users.UserRecord(
        user_id=7,
        username="alice",
        role="user",
        password_hash="neuer-hash",
        disabled=True,
    )
    stored = pool.rows[0]
    assert stored["role"] == "user"
    assert stored["disabled"] is True
    assert stored["password_hash"] == "neuer-hash"


async def test_update_keeps_unspecified_fields() -> None:
    """Nicht übergebene Felder bleiben unverändert."""
    users = _users()
    pool = FakeAdminUserPool([_db_row(7, role="admin", password_hash="alter-hash")])
    repository = users.UserRepository(pool)

    record = await repository.update(7, disabled=True)

    assert record is not None
    assert record.role == "admin"
    assert record.password_hash == "alter-hash"
    assert record.disabled is True


async def test_update_returns_none_for_unknown_id() -> None:
    """Eine unbekannte ID ergibt ``None`` und ändert keine Zeile."""
    users = _users()
    pool = FakeAdminUserPool([_db_row(7)])
    repository = users.UserRepository(pool)

    assert await repository.update(999, role="user") is None
    assert pool.rows[0]["role"] == "admin"


async def test_delete_removes_user_and_returns_true() -> None:
    """``delete`` entfernt die Zeile und meldet Erfolg."""
    users = _users()
    pool = FakeAdminUserPool([_db_row(7), _db_row(8, username="bob")])
    repository = users.UserRepository(pool)

    assert await repository.delete(7) is True
    assert [row["user_id"] for row in pool.rows] == [8]


async def test_delete_unknown_id_returns_false() -> None:
    """Eine unbekannte ID ergibt ``False`` und lässt alle Zeilen stehen."""
    users = _users()
    pool = FakeAdminUserPool([_db_row(7)])
    repository = users.UserRepository(pool)

    assert await repository.delete(999) is False
    assert len(pool.rows) == 1
