#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_admin_users_api.py
# Testing: pytest tests/unit/test_admin_users_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für die Admin-Nutzerverwaltung der Frontend-Browser-API.

Die Tests injizieren Fakes für Nutzer-Repository, Session-Store und
Token-Aussteller; es gibt keinen echten Datenbank- oder Netzwerkzugriff.
Geprüft werden Statuscodes, Antwortformen ohne Passwort-Hash sowie die
Session-Invalidierung des Zielnutzers.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.passwords import verify_password
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.users import UserRecord, UserRepository
from tests.unit.support import settings as _settings

_SESSION_COOKIE = "calc_session"
_CSRF_SECRET = "csrf-secret"
_ADMIN_ID = 7
_TARGET_ID = 8
_CLIENT_HOST = "client-a"


def _make_app(
    user_repository: FakeUserRepository,
    session_store: FakeSessionStore,
) -> FastAPI:
    """Baut eine App mit injizierten Auth-Fakes."""
    return create_frontend_app(
        settings=_settings(),
        user_repository=user_repository,
        session_store=session_store,
        token_issuer=FakeTokenIssuer(),
    )


def _client(app: FastAPI, *, host: str = _CLIENT_HOST) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client ohne echten Netzwerk-Socket."""
    transport = httpx.ASGITransport(app=app, client=(host, 12345))
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def _user_record(
    *,
    user_id: int = _ADMIN_ID,
    username: str = "ada",
    role: str = "admin",
    password_hash: str = "argon2id-hash",
    disabled: bool = False,
) -> UserRecord:
    """Erzeugt einen Nutzer-Datensatz für das Fake-Repository."""
    return UserRecord(
        user_id=user_id,
        username=username,
        role=role,
        password_hash=password_hash,
        disabled=disabled,
    )


def _identity(
    *,
    user_id: int = _ADMIN_ID,
    role: str = "admin",
    csrf_secret: str = _CSRF_SECRET,
) -> SessionIdentity:
    """Erzeugt eine geprüfte Session-Identität."""
    return SessionIdentity(user_id=user_id, username="admin", role=role, csrf_secret=csrf_secret)


def _admin_only(*, user_id: int = _ADMIN_ID) -> FakeUserRepository:
    """Repository, das nur das angemeldete Admin-Konto enthält."""
    return FakeUserRepository(
        [
            _user_record(user_id=user_id, username="ada", role="admin"),
            _user_record(user_id=_TARGET_ID, username="bob", role="user"),
        ]
    )


class FakeUserRepository:
    """Ersatz für ``UserRepository`` mit aufgezeichneten Zugriffen."""

    def __init__(self, users: Sequence[UserRecord] | None = None) -> None:
        """Indiziert die Nutzer nach ID und Name."""
        self._by_id = {user.user_id: user for user in users or []}
        self.list_calls = 0
        self.create_calls: list[tuple[str, str, str]] = []
        self.update_calls: list[dict[str, Any]] = []
        self.delete_calls: list[int] = []

    @property
    def records(self) -> list[UserRecord]:
        """Liefert alle aktuell gespeicherten Datensätze."""
        return list(self._by_id.values())

    def record(self, user_id: int) -> UserRecord | None:
        """Liefert einen Datensatz zur ID oder ``None``."""
        return self._by_id.get(user_id)

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert den Nutzer case-insensitiv zum Namen oder ``None``."""
        normalized = username.strip().casefold()
        for record in self._by_id.values():
            if record.username.casefold() == normalized:
                return record
        return None

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Nutzer zur ID oder ``None``."""
        return self._by_id.get(user_id)

    async def list_all(self) -> list[UserRecord]:
        """Liefert alle Nutzer in beliebiger Reihenfolge."""
        self.list_calls += 1
        return list(self._by_id.values())

    async def create(
        self,
        username: str,
        password_hash: str,
        role: str,
    ) -> UserRecord | None:
        """Legt einen Nutzer an oder liefert ``None`` bei vergebenem Namen."""
        self.create_calls.append((username, password_hash, role))
        normalized = username.strip().casefold()
        if any(record.username.casefold() == normalized for record in self._by_id.values()):
            return None
        user_id = 100 + len(self._by_id)
        record = _user_record(
            user_id=user_id,
            username=username.strip(),
            role=role,
            password_hash=password_hash,
        )
        self._by_id[user_id] = record
        return record

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
    ) -> UserRecord | None:
        """Aktualisiert gesetzte Felder oder liefert ``None`` bei unbekannter ID."""
        self.update_calls.append(
            {
                "user_id": user_id,
                "role": role,
                "disabled": disabled,
                "password_hash": password_hash,
            }
        )
        current = self._by_id.get(user_id)
        if current is None:
            return None
        updated = _user_record(
            user_id=current.user_id,
            username=current.username,
            role=current.role if role is None else role,
            password_hash=current.password_hash if password_hash is None else password_hash,
            disabled=current.disabled if disabled is None else disabled,
        )
        self._by_id[user_id] = updated
        return updated

    async def delete(self, user_id: int) -> bool:
        """Löscht einen Nutzer und meldet, ob er existierte."""
        self.delete_calls.append(user_id)
        return self._by_id.pop(user_id, None) is not None


class CaseSensitiveUserPool:
    """asyncpg-ähnlicher Pool mit exaktem UNIQUE wie das bisherige Schema.

    Modelliert die Datenbank, nicht das Repository: Ein Insert mit anderer
    Schreibweise kollidiert nur, wenn die Abfrage selbst ``lower(username)``
    als Konfliktziel nennt.
    """

    def __init__(self, rows: Sequence[Mapping[str, object]] | None = None) -> None:
        """Kopiert die Zeilen und initialisiert das Abfrageprotokoll."""
        self.rows: list[dict[str, object]] = [dict(row) for row in (rows or [])]
        self.queries: list[tuple[str, tuple[object, ...]]] = []

    async def fetchrow(self, query: str, *args: object) -> dict[str, object] | None:
        """Emuliert INSERT mit Konfliktziel sowie SELECT nach Name oder ID."""
        self.queries.append((query, args))
        compact = "".join(query.upper().split())
        if "INSERT" in compact:
            username = str(args[0])
            case_insensitive = "LOWER(USERNAME)" in compact
            conflict = any(
                row["username"] == username
                or (case_insensitive and str(row["username"]).casefold() == username.casefold())
                for row in self.rows
            )
            if conflict:
                return None
            user_id = 100 + len(self.rows)
            row: dict[str, object] = {
                "id": user_id,
                "user_id": user_id,
                "username": username,
                "role": str(args[2]),
                "password_hash": str(args[1]),
                "disabled": False,
            }
            self.rows.append(row)
            return row
        if "LOWER(USERNAME)" in compact:
            wanted = str(args[0]).casefold()
            return next(
                (row for row in self.rows if str(row["username"]).casefold() == wanted),
                None,
            )
        if "WHEREID=" in compact:
            return next((row for row in self.rows if row["id"] == args[-1]), None)
        return None

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Liefert alle Zeilen; die Admin-Liste braucht keine Filterung."""
        self.queries.append((query, args))
        return [dict(row) for row in self.rows]


class FakeSessionStore:
    """Ersatz für ``SessionStore`` mit aufgezeichneten Aufrufen."""

    def __init__(self, identity: SessionIdentity | None = None) -> None:
        """Speichert die Session-Antwort für ``get``."""
        self.identity = identity
        self.get_calls: list[str] = []
        self.deleted: list[str] = []
        self.deleted_users: list[int] = []
        self.csrf_checks: list[tuple[str | None, str]] = []

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Liefert feste Cookie-Werte; in diesen Tests nicht genutzt."""
        del user_id, role
        return ("raw-session", _CSRF_SECRET)

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Zeichnet den Cookie-Wert auf und liefert die vorbereitete Identität."""
        self.get_calls.append(raw_id)
        return self.identity

    async def delete(self, raw_id: str) -> None:
        """Zeichnet das Löschen einer Session auf."""
        self.deleted.append(raw_id)

    async def delete_for_user(self, user_id: int) -> None:
        """Zeichnet das Löschen aller Sessions eines Nutzers auf."""
        self.deleted_users.append(user_id)

    async def purge_expired(self) -> None:
        """Bereinigt nichts; in diesen Tests nicht benötigt."""

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Prüft den Header gegen das CSRF-Secret der Session."""
        self.csrf_checks.append((header_value, session.csrf_secret))
        return header_value is not None and header_value == session.csrf_secret


class FakeTokenIssuer:
    """Minimaler Token-Aussteller; die Admin-Endpunkte stellen keine Tokens aus."""

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Liefert ein statisches Token."""
        del subject, name, role, audience, scope
        return "token"

    def jwks(self) -> dict[str, Any]:
        """Liefert eine leere JWKS."""
        return {"keys": []}

    @property
    def ttl_seconds(self) -> int:
        """Liefert die Lebensdauer ausgestellter Tokens in Sekunden."""
        return 60


def _request_options(
    payload: dict[str, object] | None,
    *,
    csrf: str | None = None,
) -> dict[str, Any]:
    """Baut die Keyword-Argumente für eine Anfrage."""
    options: dict[str, Any] = {}
    if payload is not None:
        options["json"] = payload
    if csrf is not None:
        options["headers"] = {"X-CSRF-Token": csrf}
    return options


_ENDPOINTS: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", "/api/admin/users", None),
    (
        "POST",
        "/api/admin/users",
        {"username": "bob", "password": "geheim123", "role": "user"},
    ),
    ("PATCH", f"/api/admin/users/{_TARGET_ID}", {"role": "admin"}),
    ("DELETE", f"/api/admin/users/{_TARGET_ID}", None),
]

# Nur die schreibenden Endpunkte: sie verlangen zusätzlich ein gültiges CSRF-Token.
_WRITE_ENDPOINTS: list[tuple[str, str, dict[str, object] | None]] = [
    (
        "POST",
        "/api/admin/users",
        {"username": "carol", "password": "geheim123", "role": "user"},
    ),
    ("PATCH", f"/api/admin/users/{_TARGET_ID}", {"role": "admin"}),
    ("DELETE", f"/api/admin/users/{_TARGET_ID}", None),
]


# ---------------------------------------------------------------------------
# Authentifizierung und Autorisierung für alle Endpunkte
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("method", "path", "payload"), _ENDPOINTS)
async def test_admin_endpoints_without_session_are_unauthorized(
    method: str,
    path: str,
    payload: dict[str, object] | None,
) -> None:
    """Ohne Session antworten alle Admin-Endpunkte mit der einheitlichen 401."""
    repository = _admin_only()
    store = FakeSessionStore(identity=None)
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.request(method, path, **_request_options(payload))

    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Session"
    assert response.json() == {"detail": "Nicht angemeldet."}


@pytest.mark.parametrize(("method", "path", "payload"), _ENDPOINTS)
async def test_admin_endpoints_forbid_non_admin(
    method: str,
    path: str,
    payload: dict[str, object] | None,
) -> None:
    """Eine gültige Session ohne Admin-Rolle ergibt 403 ohne Seiteneffekte."""
    repository = FakeUserRepository(
        [
            _user_record(user_id=_ADMIN_ID, username="eve", role="user"),
            _user_record(user_id=_TARGET_ID, username="bob", role="user"),
        ]
    )
    store = FakeSessionStore(identity=_identity(user_id=_ADMIN_ID, role="user"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.request(
            method,
            path,
            cookies={_SESSION_COOKIE: "raw-session"},
            **_request_options(payload, csrf=_CSRF_SECRET),
        )

    assert response.status_code == 403
    assert repository.create_calls == []
    assert repository.update_calls == []
    assert repository.delete_calls == []
    assert store.deleted_users == []


@pytest.mark.parametrize(
    ("method", "path", "payload"),
    _WRITE_ENDPOINTS,
    ids=["create", "update", "delete"],
)
@pytest.mark.parametrize("csrf", [None, "", "falsch"], ids=["kein-header", "leer", "falsch"])
async def test_admin_write_endpoints_require_csrf(
    method: str,
    path: str,
    payload: dict[str, object] | None,
    csrf: str | None,
) -> None:
    """Ohne gültiges CSRF-Token ändern alle schreibenden Endpunkte nichts (403)."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.request(
            method,
            path,
            cookies={_SESSION_COOKIE: "raw-session"},
            **_request_options(payload, csrf=csrf),
        )

    assert response.status_code == 403
    assert repository.create_calls == []
    assert repository.update_calls == []
    assert repository.delete_calls == []
    assert repository.record(_TARGET_ID) is not None
    assert store.deleted_users == []


# ---------------------------------------------------------------------------
# GET /api/admin/users
# ---------------------------------------------------------------------------


async def test_list_users_returns_public_fields_only() -> None:
    """Die Liste enthält id, username, role und disabled, aber keinen Hash."""
    repository = FakeUserRepository(
        [
            _user_record(user_id=7, username="ada", role="admin", password_hash="admin-hash"),
            _user_record(
                user_id=8,
                username="bob",
                role="user",
                password_hash="bob-hash",
                disabled=True,
            ),
        ]
    )
    store = FakeSessionStore(identity=_identity(user_id=7, role="admin"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.get(
            "/api/admin/users",
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 200
    items = response.json()["items"]
    assert sorted(items, key=lambda item: item["id"]) == [
        {"id": 7, "username": "ada", "role": "admin", "disabled": False},
        {"id": 8, "username": "bob", "role": "user", "disabled": True},
    ]
    assert "admin-hash" not in response.text
    assert "bob-hash" not in response.text


async def test_list_users_returns_empty_items_without_users() -> None:
    """Ohne Nutzer liefert die Liste ein leeres ``items``-Array."""
    repository = FakeUserRepository()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.get(
            "/api/admin/users",
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 200
    assert response.json() == {"items": []}


# ---------------------------------------------------------------------------
# POST /api/admin/users
# ---------------------------------------------------------------------------


async def test_create_user_hashes_password_and_returns_201() -> None:
    """Ein gültiger Body legt den Nutzer mit Argon2id-Hash an."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post(
            "/api/admin/users",
            json={"username": "carol", "password": "geheim123", "role": "user"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 201
    body = response.json()
    assert isinstance(body["id"], int)
    assert body["username"] == "carol"
    assert body["role"] == "user"
    assert body["disabled"] is False
    assert "password_hash" not in body
    assert "geheim123" not in response.text
    created = repository.record(body["id"])
    assert created is not None
    assert created.password_hash != "geheim123"
    assert verify_password("geheim123", created.password_hash)
    assert store.deleted_users == []


async def test_create_user_with_existing_username_is_conflict() -> None:
    """Ein doppelter Nutzername ergibt 409 und ändert nichts."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)
    before = {record.user_id: record.username for record in repository.records}

    async with _client(app) as client:
        response = await client.post(
            "/api/admin/users",
            json={"username": "bob", "password": "geheim123", "role": "user"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 409
    assert {record.user_id: record.username for record in repository.records} == before
    assert store.deleted_users == []


async def test_create_user_with_case_variant_username_is_conflict() -> None:
    """Ein Name, der sich nur in Groß-/Kleinschreibung unterscheidet, ergibt 409."""
    pool = CaseSensitiveUserPool(
        [
            {
                "id": 7,
                "user_id": 7,
                "username": "admin",
                "role": "admin",
                "password_hash": "admin-hash",
                "disabled": False,
            }
        ]
    )
    repository = UserRepository(pool)
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)  # type: ignore[arg-type]

    async with _client(app) as client:
        response = await client.post(
            "/api/admin/users",
            json={"username": "Admin", "password": "geheim123", "role": "user"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 409
    assert [row["username"] for row in pool.rows] == ["admin"]
    assert store.deleted_users == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"username": "carol", "password": "geheim123"},
        {"username": "carol", "role": "user"},
        {"password": "geheim123", "role": "user"},
        {"username": "", "password": "geheim123", "role": "user"},
        {"username": "carol", "password": "", "role": "user"},
        {"username": "carol", "password": "geheim123", "role": "superuser"},
        {"username": "carol", "password": "geheim123", "role": "user", "disabled": True},
    ],
)
async def test_create_user_rejects_invalid_body(payload: dict[str, object]) -> None:
    """Fehlende, leere, unbekannte oder ungültige Felder ergeben 422."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post(
            "/api/admin/users",
            json=payload,
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 422
    assert repository.create_calls == []
    assert store.deleted_users == []


@pytest.mark.parametrize("username", ["   ", "\t", " \n "])
async def test_create_user_rejects_whitespace_only_username(username: str) -> None:
    """Ein Name aus reinen Leerzeichen wird nach dem Trimmen als leer abgewiesen (422)."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post(
            "/api/admin/users",
            json={"username": username, "password": "geheim123", "role": "user"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 422
    assert repository.create_calls == []
    assert store.deleted_users == []


async def test_create_user_strips_username_before_persisting() -> None:
    """Ein Name mit umgebenden Leerzeichen wird getrimmt gespeichert und zurückgegeben."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.post(
            "/api/admin/users",
            json={"username": "  admin  ", "password": "geheim123", "role": "user"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 201
    assert response.json()["username"] == "admin"
    assert repository.create_calls[0][0] == "admin"
    created = repository.record(response.json()["id"])
    assert created is not None
    assert created.username == "admin"


# ---------------------------------------------------------------------------
# PATCH /api/admin/users/{user_id}
# ---------------------------------------------------------------------------


async def test_update_role_returns_user_and_invalidates_sessions() -> None:
    """Ein Rollenwechsel liefert 200 und löscht die Sessions des Zielnutzers."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.patch(
            f"/api/admin/users/{_TARGET_ID}",
            json={"role": "admin"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == _TARGET_ID
    assert body["username"] == "bob"
    assert body["role"] == "admin"
    assert body["disabled"] is False
    assert "password_hash" not in body
    updated = repository.record(_TARGET_ID)
    assert updated is not None
    assert updated.role == "admin"
    assert store.deleted_users == [_TARGET_ID]


async def test_update_disabled_flag_invalidates_sessions() -> None:
    """Das Deaktivieren liefert 200 und löscht die Sessions des Zielnutzers."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.patch(
            f"/api/admin/users/{_TARGET_ID}",
            json={"disabled": True},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 200
    assert response.json()["disabled"] is True
    updated = repository.record(_TARGET_ID)
    assert updated is not None
    assert updated.disabled is True
    assert store.deleted_users == [_TARGET_ID]


async def test_update_password_hashes_and_invalidates_sessions() -> None:
    """Ein Passwortwechsel speichert den Argon2id-Hash und löscht Sessions."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.patch(
            f"/api/admin/users/{_TARGET_ID}",
            json={"password": "neuesGeheimnis"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 200
    assert "password_hash" not in response.json()
    assert "neuesGeheimnis" not in response.text
    updated = repository.record(_TARGET_ID)
    assert updated is not None
    assert updated.password_hash != "neuesGeheimnis"
    assert verify_password("neuesGeheimnis", updated.password_hash)
    assert store.deleted_users == [_TARGET_ID]


async def test_update_multiple_fields_invalidates_sessions_exactly_once() -> None:
    """Mehrere Änderungen in einem Request löschen die Sessions nur einmal."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.patch(
            f"/api/admin/users/{_TARGET_ID}",
            json={"role": "admin", "disabled": True, "password": "neuesGeheimnis"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 200
    assert store.deleted_users == [_TARGET_ID]


async def test_update_unknown_user_is_not_found() -> None:
    """Eine unbekannte ID ergibt 404 ohne Session-Löschung."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.patch(
            "/api/admin/users/999",
            json={"role": "admin"},
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 404
    # Die Session wurde geprüft: der 404 stammt aus der Admin-Route, nicht vom Router.
    assert store.get_calls == ["raw-session"]
    assert store.deleted_users == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"unbekannt": 1},
        {"role": "superuser"},
        {"disabled": "ja"},
    ],
)
async def test_update_rejects_invalid_body(payload: dict[str, object]) -> None:
    """Leere oder ungültige Body-Objekte ergeben 422 ohne Seiteneffekte."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.patch(
            f"/api/admin/users/{_TARGET_ID}",
            json=payload,
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 422
    assert repository.update_calls == []
    assert store.deleted_users == []


@pytest.mark.parametrize("payload", [{"role": "user"}, {"disabled": True}])
async def test_update_prevents_self_lockout(payload: dict[str, object]) -> None:
    """Die eigene Rolle zu entziehen oder sich zu deaktivieren ergibt 400."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity(user_id=_ADMIN_ID, role="admin"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.patch(
            f"/api/admin/users/{_ADMIN_ID}",
            json=payload,
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 400
    own = repository.record(_ADMIN_ID)
    assert own is not None
    assert own.role == "admin"
    assert own.disabled is False
    assert store.deleted_users == []


# ---------------------------------------------------------------------------
# DELETE /api/admin/users/{user_id}
# ---------------------------------------------------------------------------


async def test_delete_user_returns_204_and_invalidates_sessions() -> None:
    """Das Löschen liefert 204 ohne Body und löscht die Sessions des Zielnutzers."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.delete(
            f"/api/admin/users/{_TARGET_ID}",
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 204
    assert response.content == b""
    assert repository.record(_TARGET_ID) is None
    assert store.deleted_users == [_TARGET_ID]


async def test_delete_unknown_user_is_not_found() -> None:
    """Eine unbekannte ID ergibt 404 ohne Session-Löschung."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity())
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.delete(
            "/api/admin/users/999",
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 404
    # Die Session wurde geprüft: der 404 stammt aus der Admin-Route, nicht vom Router.
    assert store.get_calls == ["raw-session"]
    assert store.deleted_users == []


async def test_delete_own_account_is_rejected() -> None:
    """Das eigene Konto zu löschen ergibt 400 und bleibt bestehen."""
    repository = _admin_only()
    store = FakeSessionStore(identity=_identity(user_id=_ADMIN_ID, role="admin"))
    app = _make_app(repository, store)

    async with _client(app) as client:
        response = await client.delete(
            f"/api/admin/users/{_ADMIN_ID}",
            headers={"X-CSRF-Token": _CSRF_SECRET},
            cookies={_SESSION_COOKIE: "raw-session"},
        )

    assert response.status_code == 400
    assert repository.record(_ADMIN_ID) is not None
    assert store.deleted_users == []
