#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_auth_api_edges.py
# Testing: pytest tests/unit/test_frontend_auth_api_edges.py
# Frameworks: ruff, pytest, fastapi, httpx

"""Regressionstests für Randfälle der Browser-Auth-API (TASK-60, Validator).

F1: leeres oder nur aus Leerzeichen bestehendes Passwort im PATCH liefert 422
statt 500, ohne den Zielnutzer zu ändern. F3: ein nur aus Leerraum bestehender
Benutzername beim Anlegen liefert 422. F4a: ein Nicht-ASCII-Wert im
X-CSRF-Token-Header liefert 403 mit exakter Meldung statt 500. Die
CSRF-Prüfung der Session-Attrappe delegiert an den echten PostgresSessionStore,
damit der Produktcodepfad geprüft wird. HTTP über ASGITransport ohne Netz.
"""

from __future__ import annotations

from typing import Final, cast

import httpx
import pytest

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import PostgresSessionStore, SessionIdentity
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import DatabasePool, UserRecord
from services.frontend.auth_api import CSRF_INVALID_DETAIL
from services.frontend.config import FrontendSettings

ROH_ID: Final[str] = "sitzung-roh-id-1234567890"
CSRF_W: Final[str] = "csrf1"
CSRF_KOPF: Final[dict[str, str]] = {"X-CSRF-Token": CSRF_W}
HASH_W: Final[str] = "$argon2id$platzhalter"
ADMIN_RECORD: Final[UserRecord] = UserRecord(1, "admin", "admin", HASH_W, False)
ZIEL_RECORD: Final[UserRecord] = UserRecord(2, "user1", "user", HASH_W, False)
ADMIN_IDENT: Final[SessionIdentity] = SessionIdentity(1, "admin", "admin", CSRF_W)
_ISSUER: Final[TokenIssuer] = TokenIssuer()


class FakeRandLeser:
    """Benanntes Lese-Repository mit genau einem Admin-Konto."""

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert den Admin nur für den passenden Namen."""
        return ADMIN_RECORD if username == "admin" else None

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Admin nur für die ID 1."""
        return ADMIN_RECORD if user_id == 1 else None


class FakeRandAdmin:
    """Benanntes Admin-Repository: protokolliert create und update."""

    def __init__(self) -> None:
        """Initialisiert die Aufrufprotokolle."""
        self.anlege_aufrufe: list[tuple[str, str, str]] = []
        self.update_aufrufe: list[tuple[int, str | None, bool | None, str | None]] = []

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Protokolliert die Anlage und liefert einen neuen Record."""
        self.anlege_aufrufe.append((username, password_hash, role))
        return UserRecord(9, username, role, password_hash, False)

    async def list_all(self) -> list[UserRecord]:
        """Liefert die beiden Testkonten."""
        return [ADMIN_RECORD, ZIEL_RECORD]

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Protokolliert das Update; nur der Zielnutzer existiert."""
        self.update_aufrufe.append((user_id, role, disabled, password_hash))
        return ZIEL_RECORD if user_id == 2 else None

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """In diesen Randfällen nicht genutzt."""
        return False


class FakeRandTresor:
    """Benannter Session-Store; die CSRF-Prüfung delegiert an den echten Store."""

    def __init__(self) -> None:
        """Initialisiert den echten CSRF-Prüfer ohne Pool-Zugriff."""
        self._echte_pruefung = PostgresSessionStore(cast("DatabasePool", None))

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Liefert die feste rohe ID und das feste CSRF-Secret."""
        return ROH_ID, CSRF_W

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Liefert die Admin-Identität nur für die bekannte rohe ID."""
        return ADMIN_IDENT if raw_id == ROH_ID else None

    async def delete(self, raw_id: str) -> None:
        """In diesen Randfällen ohne Protokollierung."""

    async def delete_for_user(self, user_id: int, *, conn: object | None = None) -> None:
        """In diesen Randfällen ohne Protokollierung."""

    async def purge_expired(self) -> None:
        """In diesen Randfällen nicht genutzt."""

    async def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Prüft über den echten PostgresSessionStore (Produktcodepfad)."""
        return await self._echte_pruefung.validate_csrf(header_value, session)


class FakeRandProbe:
    """Benannte Health-Probe: meldet immer Gesundheit."""

    async def is_healthy(self) -> bool:
        """Meldet Gesundheit."""
        return True


class RandUmgebung:
    """Bündelt Client und Admin-Protokoll eines Randfall-Tests."""

    def __init__(self) -> None:
        """Baut die App mit injizierten Fakes und gesetztem Session-Cookie."""
        self.admin = FakeRandAdmin()
        app = create_frontend_app(
            settings=FrontendSettings(),
            user_repository=FakeRandLeser(),
            admin_repository=self.admin,
            session_store=FakeRandTresor(),
            token_issuer=_ISSUER,
            health_probe=FakeRandProbe(),
        )
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )
        self.client.cookies.set("calc_session", ROH_ID)


@pytest.mark.parametrize("pw_wert", ["", "   "], ids=["leer", "nur-leerzeichen"])
async def test_patch_leeres_passwort_422_kein_500(pw_wert: str) -> None:
    """F1: leeres/Leerzeichen-Passwort im PATCH liefert 422; kein Update erfolgt."""
    umg = RandUmgebung()
    async with umg.client as client:
        antwort = await client.patch(
            "/api/admin/users/2", headers=CSRF_KOPF, json={"password": pw_wert}
        )
    assert antwort.status_code == 422
    assert umg.admin.update_aufrufe == []


@pytest.mark.parametrize("name", ["   ", "\t"], ids=["leerzeichen", "tab"])
async def test_create_leerzeichen_name_422(name: str) -> None:
    """F3: ein nur aus Leerraum bestehender Benutzername liefert 422, keine Anlage."""
    umg = RandUmgebung()
    async with umg.client as client:
        antwort = await client.post(
            "/api/admin/users",
            headers=CSRF_KOPF,
            json={"username": name, "password": "neu-pw", "role": "user"},
        )
    assert antwort.status_code == 422
    assert umg.admin.anlege_aufrufe == []


@pytest.mark.parametrize("kopf_wert", ["ä", "csrf-ü"], ids=["umlaut", "gemischt"])
async def test_csrf_nicht_ascii_403_kein_500(kopf_wert: str) -> None:
    """F4a: Nicht-ASCII im X-CSRF-Token-Header liefert 403 mit exakter Meldung."""
    umg = RandUmgebung()
    # Als latin-1-Bytes senden: httpx lehnt Nicht-ASCII-str ab, Starlette dekodiert latin-1.
    roh_header = kopf_wert.encode("latin-1")
    async with umg.client as client:
        antwort = await client.post("/api/logout", headers={b"X-CSRF-Token": roh_header})
    assert antwort.status_code == 403
    assert antwort.json() == {"detail": CSRF_INVALID_DETAIL}
