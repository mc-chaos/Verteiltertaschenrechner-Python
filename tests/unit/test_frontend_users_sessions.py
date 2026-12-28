#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_users_sessions.py
# Testing: pytest tests/unit/test_frontend_users_sessions.py
# Frameworks: ruff, pytest, asyncpg

"""Unit-Tests für Nutzer-Repository und Session-Store des Frontend-BFF (TASK-60).

Geprüft werden normalize_username, die SQL-Verträge von PostgresUserRepository
(ON CONFLICT, lower(username), COALESCE, DELETE-Status) und von
PostgresSessionStore (Hash-only-Speicherung, Join auf users, Ablauf- und
Inaktivitätsprüfung, Touch-Intervall, CSRF-Vergleich). Alle DB-Zugriffe laufen
über benannte Fake-Klassen mit injizierter Uhr.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from types import TracebackType
from typing import Final

import pytest

from services.frontend.auth.sessions import PostgresSessionStore, SessionIdentity
from services.frontend.auth.users import PostgresUserRepository, UserRecord, normalize_username

JETZT: Final[float] = 1_800_000_000.0
HASH_W: Final[str] = "$argon2id$platzhalter"
CSRF_W: Final[str] = "csrf1"
ROH_ID: Final[str] = "sitzung-roh-id-1234567890"
SHA256_MUSTER: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")
USER_ZEILE: Final[dict[str, object]] = {
    "id": 1,
    "username": "admin",
    "password_hash": HASH_W,
    "role": "admin",
    "disabled": False,
}


def _zeitstempel(delta: float) -> datetime:
    """Bildet einen UTC-Zeitstempel relativ zur eingefrorenen Testzeit."""
    return datetime.fromtimestamp(JETZT + delta, UTC)


def _sitzungs_zeile(expires_delta: float = 3600.0, seen_delta: float = -10.0) -> dict[str, object]:
    """Baut eine sessions-Zeile mit einstellbarer Ablauf- und Inaktivitätszeit."""
    return {
        "user_id": 7,
        "username": "user1",
        "role": "user",
        "csrf_secret": CSRF_W,
        "expires_at": _zeitstempel(expires_delta),
        "last_seen": _zeitstempel(seen_delta),
    }


class FakeVerbindung:
    """Benannte DB-Verbindung: protokolliert SQL und Parameter, liefert Zeilen."""

    def __init__(
        self,
        zeile: dict[str, object] | None = None,
        zeilen: Sequence[dict[str, object]] = (),
        status: str = "DELETE 1",
    ) -> None:
        """Initialisiert die Attrappe mit Antwortzeilen und Execute-Status."""
        self.aufrufe: list[tuple[str, str, tuple[object, ...]]] = []
        self._zeile = zeile
        self._zeilen = list(zeilen)
        self._status = status

    async def fetchrow(self, query: str, *args: object) -> dict[str, object] | None:
        """Protokolliert die Abfrage und liefert die konfigurierte Einzelzeile."""
        self.aufrufe.append(("fetchrow", query, args))
        return self._zeile

    async def fetch(self, query: str, *args: object) -> list[dict[str, object]]:
        """Protokolliert die Abfrage und liefert die konfigurierten Zeilen."""
        self.aufrufe.append(("fetch", query, args))
        return self._zeilen

    async def execute(self, query: str, *args: object) -> str:
        """Protokolliert die Ausführung und liefert den konfigurierten Status."""
        self.aufrufe.append(("execute", query, args))
        return self._status

    def sql_von(self, methode: str) -> list[str]:
        """Liefert alle SQL-Texte der gegebenen Methode in Kleinschreibung."""
        return [" ".join(q.lower().split()) for m, q, _ in self.aufrufe if m == methode]


class FakePoolKontext:
    """Benannter Pool-Kontext: leiht die Fake-Verbindung und gibt sie zurück."""

    def __init__(self, verbindung: FakeVerbindung) -> None:
        """Initialisiert den Kontext mit der zu verleihenden Verbindung."""
        self._verbindung = verbindung

    async def __aenter__(self) -> FakeVerbindung:
        """Leiht die Fake-Verbindung aus."""
        return self._verbindung

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Gibt die Verbindung zurück; Ausnahmen werden nicht verschluckt."""
        return False


class FakePool:
    """Benannter Connection-Pool: acquire liefert die Fake-Verbindung."""

    def __init__(self, verbindung: FakeVerbindung) -> None:
        """Initialisiert den Pool mit der Fake-Verbindung."""
        self._verbindung = verbindung

    def acquire(self) -> AbstractAsyncContextManager[object]:
        """Entleiht die Fake-Verbindung als asynchronen Kontextmanager."""
        return FakePoolKontext(self._verbindung)


@pytest.mark.parametrize(
    ("roh", "normalisiert"),
    [("  Admin  ", "admin"), ("USER1", "user1"), ("Straße", "strasse")],
    ids=["strip", "casefold", "sz-casefold"],
)
def test_normalize_username_strip_und_casefold(roh: str, normalisiert: str) -> None:
    """Normalisierung entfernt Leerraum und faltet die Groß-/Kleinschreibung."""
    assert normalize_username(roh) == normalisiert


async def test_user_create_on_conflict_und_normalisiert() -> None:
    """create normalisiert den Namen und nutzt ON CONFLICT DO NOTHING RETURNING."""
    zeile: dict[str, object] = {
        "id": 9,
        "username": "neu",
        "password_hash": HASH_W,
        "role": "user",
        "disabled": False,
    }
    verbindung = FakeVerbindung(zeile=zeile)
    repo = PostgresUserRepository(FakePool(verbindung))
    record = await repo.create("  Neu  ", HASH_W, "user")
    assert record == UserRecord(9, "neu", "user", HASH_W, False)
    sql = verbindung.sql_von("fetchrow")[0]
    assert "insert into users" in sql
    assert "on conflict" in sql
    assert "do nothing" in sql
    assert "returning" in sql
    parameter = verbindung.aufrufe[0][2]
    assert "neu" in parameter
    assert HASH_W in parameter
    assert "user" in parameter


async def test_user_create_konflikt_liefert_none() -> None:
    """Bei Namenskonflikt (keine RETURNING-Zeile) liefert create None."""
    repo = PostgresUserRepository(FakePool(FakeVerbindung(zeile=None)))
    assert await repo.create("admin", HASH_W, "admin") is None


async def test_user_get_by_username_case_insensitiv() -> None:
    """get_by_username vergleicht über lower(username) und liefert den Record."""
    verbindung = FakeVerbindung(zeile=USER_ZEILE)
    repo = PostgresUserRepository(FakePool(verbindung))
    assert await repo.get_by_username("Admin") == UserRecord(1, "admin", "admin", HASH_W, False)
    sql = verbindung.sql_von("fetchrow")[0]
    assert "lower(username)" in sql
    erster = verbindung.aufrufe[0][2][0]
    assert isinstance(erster, str)
    assert erster.lower() == "admin"


async def test_user_get_by_username_unbekannt_liefert_none() -> None:
    """Ein unbekannter Name liefert None."""
    repo = PostgresUserRepository(FakePool(FakeVerbindung(zeile=None)))
    assert await repo.get_by_username("niemand") is None


async def test_user_get_by_id() -> None:
    """get_by_id filtert über die ID und liefert den Record."""
    verbindung = FakeVerbindung(zeile=USER_ZEILE)
    repo = PostgresUserRepository(FakePool(verbindung))
    assert await repo.get_by_id(1) == UserRecord(1, "admin", "admin", HASH_W, False)
    assert 1 in verbindung.aufrufe[0][2]


async def test_user_list_all() -> None:
    """list_all liefert alle Zeilen als UserRecord-Instanzen."""
    zweite = dict(USER_ZEILE, id=2, username="user1", role="user")
    verbindung = FakeVerbindung(zeilen=[USER_ZEILE, zweite])
    repo = PostgresUserRepository(FakePool(verbindung))
    assert await repo.list_all() == [
        UserRecord(1, "admin", "admin", HASH_W, False),
        UserRecord(2, "user1", "user", HASH_W, False),
    ]


async def test_user_update_coalesce() -> None:
    """update ändert Felder über COALESCE und liefert den geänderten Record."""
    geaendert = dict(USER_ZEILE, role="user", disabled=True)
    verbindung = FakeVerbindung(zeile=geaendert)
    repo = PostgresUserRepository(FakePool(verbindung))
    record = await repo.update(1, role="user", disabled=True, password_hash=HASH_W)
    assert record == UserRecord(1, "admin", "user", HASH_W, True)
    sql = verbindung.sql_von("fetchrow")[0]
    assert "update users" in sql
    assert "coalesce" in sql
    parameter = verbindung.aufrufe[0][2]
    assert 1 in parameter
    assert "user" in parameter
    assert True in parameter
    assert HASH_W in parameter


async def test_user_update_unbekannte_id_liefert_none() -> None:
    """update einer unbekannten ID liefert None."""
    repo = PostgresUserRepository(FakePool(FakeVerbindung(zeile=None)))
    assert await repo.update(999, role="user") is None


@pytest.mark.parametrize(("status", "erwartet"), [("DELETE 1", True), ("DELETE 0", False)])
async def test_user_delete_status(status: str, erwartet: bool) -> None:
    """delete meldet Erfolg über den DELETE-Status der Ausführung."""
    verbindung = FakeVerbindung(status=status)
    repo = PostgresUserRepository(FakePool(verbindung))
    assert await repo.delete(5) is erwartet
    sql = verbindung.sql_von("execute")[0]
    assert "delete from users" in sql
    assert 5 in verbindung.aufrufe[0][2]


async def test_session_create_speichert_nur_den_hash() -> None:
    """create speichert den SHA-256-Hash der rohen ID, nie die rohe ID selbst."""
    verbindung = FakeVerbindung()
    store = PostgresSessionStore(FakePool(verbindung), clock=lambda: JETZT)
    roh_id, csrf = await store.create(7, "user")
    assert len(roh_id) >= 32
    assert len(csrf) >= 16
    assert roh_id != csrf
    insert_sql = verbindung.sql_von("execute")[0]
    assert "insert into sessions" in insert_sql
    parameter = verbindung.aufrufe[0][2]
    erwartet_hash = hashlib.sha256(roh_id.encode("utf-8")).hexdigest()
    assert erwartet_hash in parameter
    assert SHA256_MUSTER.match(erwartet_hash)
    assert roh_id not in parameter
    assert 7 in parameter
    assert csrf in parameter
    assert _zeitstempel(43200) in parameter


async def test_session_get_joint_users_und_liefert_identitaet() -> None:
    """get joint users, filtert deaktivierte Konten und liefert die Identität."""
    verbindung = FakeVerbindung(zeile=_sitzungs_zeile())
    store = PostgresSessionStore(FakePool(verbindung), clock=lambda: JETZT)
    identitaet = await store.get(ROH_ID)
    assert identitaet == SessionIdentity(7, "user1", "user", CSRF_W)
    sql = verbindung.sql_von("fetchrow")[0]
    assert "sessions" in sql
    assert "join" in sql
    assert "users" in sql
    assert "disabled" in sql
    assert hashlib.sha256(ROH_ID.encode("utf-8")).hexdigest() in verbindung.aufrufe[0][2]


@pytest.mark.parametrize(
    ("zeile", "grund"),
    [
        (_sitzungs_zeile(expires_delta=-1.0), "abgelaufen"),
        (_sitzungs_zeile(seen_delta=-1801.0), "inaktiv"),
    ],
    ids=["abgelaufen", "inaktivitaet"],
)
async def test_session_get_abgelaufen_loescht_und_liefert_none(
    zeile: dict[str, object], grund: str
) -> None:
    """Abgelaufene oder inaktive Sessions werden gelöscht und liefern None."""
    verbindung = FakeVerbindung(zeile=zeile)
    store = PostgresSessionStore(FakePool(verbindung), clock=lambda: JETZT)
    assert await store.get(ROH_ID) is None
    loesch_sql = [sql for sql in verbindung.sql_von("execute") if "delete from sessions" in sql]
    assert loesch_sql, f"Keine Löschung trotz {grund}."
    assert hashlib.sha256(ROH_ID.encode("utf-8")).hexdigest() in verbindung.aufrufe[-1][2]


@pytest.mark.parametrize(
    ("seen_delta", "touch_erwartet"), [(-10.0, False), (-120.0, True)], ids=["frisch", "faellig"]
)
async def test_session_touch_nach_intervall(seen_delta: float, touch_erwartet: bool) -> None:
    """last_seen wird nur nach Ablauf des Touch-Intervalls aktualisiert."""
    verbindung = FakeVerbindung(zeile=_sitzungs_zeile(seen_delta=seen_delta))
    store = PostgresSessionStore(FakePool(verbindung), clock=lambda: JETZT)
    assert await store.get(ROH_ID) is not None
    touch_sql = [sql for sql in verbindung.sql_von("execute") if "update sessions" in sql]
    assert bool(touch_sql) is touch_erwartet
    if touch_erwartet:
        assert "last_seen" in touch_sql[0]


async def test_session_delete_nutzt_hash() -> None:
    """delete löscht über den SHA-256-Hash der rohen ID."""
    verbindung = FakeVerbindung()
    store = PostgresSessionStore(FakePool(verbindung), clock=lambda: JETZT)
    await store.delete(ROH_ID)
    sql = verbindung.sql_von("execute")[0]
    assert "delete from sessions" in sql
    parameter = verbindung.aufrufe[0][2]
    assert hashlib.sha256(ROH_ID.encode("utf-8")).hexdigest() in parameter
    assert ROH_ID not in parameter


async def test_session_delete_for_user() -> None:
    """delete_for_user löscht alle Sessions des Nutzers über die user_id."""
    verbindung = FakeVerbindung()
    store = PostgresSessionStore(FakePool(verbindung), clock=lambda: JETZT)
    await store.delete_for_user(7)
    sql = verbindung.sql_von("execute")[0]
    assert "delete from sessions" in sql
    assert "user_id" in sql
    assert 7 in verbindung.aufrufe[0][2]


async def test_session_purge_expired() -> None:
    """purge_expired löscht abgelaufene Sessions über expires_at."""
    verbindung = FakeVerbindung()
    store = PostgresSessionStore(FakePool(verbindung), clock=lambda: JETZT)
    await store.purge_expired()
    sql = verbindung.sql_von("execute")[0]
    assert "delete from sessions" in sql
    assert "expires_at" in sql


@pytest.mark.parametrize(
    ("header", "erwartet"),
    [(CSRF_W, True), (None, False), ("falsch", False), ("", False)],
    ids=["exakt", "fehlt", "falsch", "leer"],
)
async def test_session_validate_csrf(header: str | None, erwartet: bool) -> None:
    """Nur der exakte Header-Wert zum Session-Secret besteht die CSRF-Prüfung."""
    store = PostgresSessionStore(FakePool(FakeVerbindung()), clock=lambda: JETZT)
    sitzung = SessionIdentity(7, "user1", "user", CSRF_W)
    assert await store.validate_csrf(header, sitzung) is erwartet
