#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_auth_api.py
# Testing: pytest tests/unit/test_frontend_auth_api.py
# Frameworks: ruff, pytest, fastapi, httpx

"""Unit-Tests für die Browser-Auth-API des Frontend-BFF (TASK-60).

Login, Session, Logout und Admin-Endpunkte mit benannten Fakes über
ASGITransport ohne Netz; Fehlermeldungen und Cookie-Attribute exakt.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from dataclasses import replace
from typing import Final, cast

import httpx
import pytest
from argon2 import PasswordHasher  # pyright: ignore[reportMissingTypeStubs]
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import UserRecord
from services.frontend.auth_api import (
    ADMIN_REQUIRED_DETAIL,
    CSRF_INVALID_DETAIL,
    LOGIN_FAILED_DETAIL,
    NOT_AUTHENTICATED_DETAIL,
    SELF_DELETE_DETAIL,
    SELF_LOCK_DETAIL,
    USER_NOT_FOUND_DETAIL,
    USERNAME_TAKEN_DETAIL,
)
from services.frontend.config import FrontendSettings

ADM_PW: Final[str] = "adm-pw"
U1_PW: Final[str] = "u1-pw"
NEU_PW: Final[str] = "neu-pw"
ROH_ID: Final[str] = "sitzung-roh-id-1234567890"
CSRF_W: Final[str] = "csrf1"
CSRF_KOPF: Final[dict[str, str]] = {"X-CSRF-Token": CSRF_W}
ADMIN_HASH: Final[str] = PasswordHasher().hash(ADM_PW)
USER_HASH: Final[str] = PasswordHasher().hash(U1_PW)
ADMIN_RECORD: Final[UserRecord] = UserRecord(1, "admin", "admin", ADMIN_HASH, False)
USER_RECORD: Final[UserRecord] = UserRecord(2, "user1", "user", USER_HASH, False)
GESPERRT_RECORD: Final[UserRecord] = UserRecord(3, "gesperrt", "user", USER_HASH, True)
ADMIN_IDENT: Final[SessionIdentity] = SessionIdentity(1, "admin", "admin", CSRF_W)
USER_IDENT: Final[SessionIdentity] = SessionIdentity(2, "user1", "user", CSRF_W)
_ISSUER: Final[TokenIssuer] = TokenIssuer()


class FakeNutzerLeser:
    """Benanntes Lese-Repository: beantwortet Namens- und ID-Abfragen."""

    def __init__(self, records: list[UserRecord]) -> None:
        """Initialisiert das Repository mit den gegebenen Nutzerzeilen."""
        self._byname = {r.username: r for r in records}
        self._byid = {r.user_id: r for r in records}
        self.abfragen: list[str] = []

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Protokolliert die Namensabfrage und liefert den Record oder None."""
        self.abfragen.append(username)
        return self._byname.get(username)

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Record zur ID oder None."""
        return self._byid.get(user_id)


class FakeNutzerAdmin:
    """Benanntes Admin-Repository: protokolliert create/update/delete."""

    def __init__(self, records: list[UserRecord]) -> None:
        """Initialisiert das Repository mit den gegebenen Nutzerzeilen."""
        self._byid = {r.user_id: r for r in records}
        self.anlege_aufrufe: list[tuple[str, str, str]] = []
        self.update_aufrufe: list[tuple[int, str | None, bool | None, str | None]] = []
        self.delete_aufrufe: list[int] = []
        self._naechste_id = max(self._byid) + 1

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Legt an; bei bekanntem Namen wird None (Konflikt) geliefert."""
        self.anlege_aufrufe.append((username, password_hash, role))
        if any(r.username == username for r in self._byid.values()):
            return None
        record = UserRecord(self._naechste_id, username, role, password_hash, False)
        self._naechste_id += 1
        self._byid[record.user_id] = record
        return record

    async def list_all(self) -> list[UserRecord]:
        """Liefert alle Nutzerzeilen."""
        return list(self._byid.values())

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Ändert die gesetzten Felder; unbekannte IDs liefern None."""
        self.update_aufrufe.append((user_id, role, disabled, password_hash))
        record = self._byid.get(user_id)
        if record is None:
            return None
        geaendert = replace(
            record,
            role=role if role is not None else record.role,
            disabled=disabled if disabled is not None else record.disabled,
            password_hash=password_hash if password_hash is not None else record.password_hash,
        )
        self._byid[user_id] = geaendert
        return geaendert

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """Löscht die Zeile und meldet Erfolg."""
        self.delete_aufrufe.append(user_id)
        return self._byid.pop(user_id, None) is not None


class FakeSitzungsTresor:
    """Benannter Session-Store: feste rohe ID und festes CSRF-Secret."""

    def __init__(self, identitaet: SessionIdentity | None) -> None:
        """Initialisiert den Store mit der Identität der gültigen Session."""
        self._identitaet = identitaet
        self.create_aufrufe: list[tuple[int, str]] = []
        self.delete_aufrufe: list[str] = []
        self.fuer_nutzer_aufrufe: list[int] = []

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Protokolliert die Anlage und liefert rohe ID und CSRF-Secret."""
        self.create_aufrufe.append((user_id, role))
        return ROH_ID, CSRF_W

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Liefert die Identität nur für die bekannte rohe ID."""
        return self._identitaet if raw_id == ROH_ID else None

    async def delete(self, raw_id: str) -> None:
        """Protokolliert die Löschung."""
        self.delete_aufrufe.append(raw_id)

    async def delete_for_user(self, user_id: int, *, conn: object | None = None) -> None:
        """Protokolliert die Löschung aller Sessions eines Nutzers."""
        self.fuer_nutzer_aufrufe.append(user_id)

    async def purge_expired(self) -> None:
        """Im API-Test nicht genutzt."""

    async def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Vergleicht den Header mit dem Secret der Session."""
        return header_value == session.csrf_secret


class FakeZustandsPruefer:
    """Benannte Health-Probe: meldet einen festen Zustand."""

    async def is_healthy(self) -> bool:
        """Meldet immer Gesundheit."""
        return True


class ApiUmgebung:
    """Bündelt Client und Fakes eines API-Testfalls."""

    def __init__(
        self,
        identitaet: SessionIdentity | None = ADMIN_IDENT,
        basis: str = "http://testserver",
    ) -> None:
        """Baut die App mit vollständig injizierten Fakes."""
        self.leser = FakeNutzerLeser([ADMIN_RECORD, USER_RECORD, GESPERRT_RECORD])
        self.admin = FakeNutzerAdmin([ADMIN_RECORD, USER_RECORD])
        self.tresor = FakeSitzungsTresor(identitaet)
        app: FastAPI = create_frontend_app(
            settings=FrontendSettings(),
            user_repository=self.leser,
            admin_repository=self.admin,
            session_store=self.tresor,
            token_issuer=_ISSUER,
            health_probe=FakeZustandsPruefer(),
        )
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=basis)
        if identitaet is not None:
            self.client.cookies.set("calc_session", ROH_ID)


@pytest.fixture
async def umg() -> AsyncGenerator[ApiUmgebung]:
    """Stellt eine Admin-Umgebung bereit und schließt den Client danach."""
    umgebung = ApiUmgebung()
    yield umgebung
    await umgebung.client.aclose()


def _set_cookie(antwort: httpx.Response, name: str) -> str:
    """Liefert den Set-Cookie-Header des genannten Cookies oder bricht ab."""
    for wert in antwort.headers.get_list("set-cookie"):
        if wert.lower().startswith(f"{name}="):
            return wert
    raise AssertionError(f"Cookie {name} fehlt in der Antwort.")


async def _login(
    client: httpx.AsyncClient, name: str = "admin", pw: str = ADM_PW
) -> httpx.Response:
    """Schickt einen Login-Body an die API."""
    return await client.post("/api/login", json={"username": name, "password": pw})


async def test_login_erfolg_setzt_cookies_und_identitaet(umg: ApiUmgebung) -> None:
    """Erfolg liefert die Identität und beide Cookies mit korrekten Attributen."""
    antwort = await _login(umg.client)
    assert antwort.status_code == 200
    assert antwort.json() == {"user": {"name": "admin", "role": "admin"}}
    sitzung = _set_cookie(antwort, "calc_session")
    assert f"calc_session={ROH_ID}" in sitzung
    tief = sitzung.lower()
    assert "httponly" in tief and "samesite=lax" in tief and "path=/" in tief
    assert "secure" not in tief
    csrf = _set_cookie(antwort, "calc_csrf").lower()
    assert "httponly" not in csrf and "samesite=lax" in csrf and "path=/" in csrf
    assert umg.tresor.create_aufrufe == [(1, "admin")]


@pytest.mark.parametrize("modus", ["https", "forwarded"], ids=["tls", "x-forwarded-proto"])
async def test_login_secure_nur_bei_tls(modus: str) -> None:
    """Secure erscheint nur bei HTTPS beziehungsweise X-Forwarded-Proto https."""
    basis = "https://testserver" if modus == "https" else "http://testserver"
    umgebung = ApiUmgebung(basis=basis)
    kopf = {"X-Forwarded-Proto": "https"} if modus == "forwarded" else {}
    async with umgebung.client as client:
        antwort = await client.post(
            "/api/login", json={"username": "admin", "password": ADM_PW}, headers=kopf
        )
    assert antwort.status_code == 200
    assert "secure" in _set_cookie(antwort, "calc_session").lower()
    assert "secure" in _set_cookie(antwort, "calc_csrf").lower()


@pytest.mark.parametrize(
    ("name", "pw"),
    [("niemand", ADM_PW), ("admin", "falsch"), ("gesperrt", U1_PW)],
    ids=["unbekannt", "falsches-pw", "deaktiviert"],
)
async def test_login_fehler_einheitlich_401(umg: ApiUmgebung, name: str, pw: str) -> None:
    """Unbekannt, falsch und deaktiviert antworten identisch mit 401 und Challenge."""
    antwort = await _login(umg.client, name, pw)
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": LOGIN_FAILED_DETAIL}
    assert antwort.headers["www-authenticate"] == "Session"
    assert umg.tresor.create_aufrufe == []
    assert umg.leser.abfragen == [name]


@pytest.mark.parametrize(
    "body",
    [
        {"username": "admin"},
        {"username": "admin", "password": ADM_PW, "extra": "x"},
        {"username": "", "password": ADM_PW},
    ],
    ids=["pw-fehlt", "extra-feld", "name-leer"],
)
async def test_login_ungueltiger_body_422(umg: ApiUmgebung, body: dict[str, str]) -> None:
    """Ungültige Login-Bodies werden mit 422 abgewiesen."""
    antwort = await umg.client.post("/api/login", json=body)
    assert antwort.status_code == 422


async def test_login_sechster_versuch_429_mit_retry_after(umg: ApiUmgebung) -> None:
    """Der sechste Versuch im Fenster liefert 429 mit Retry-After."""
    for _ in range(5):
        assert (await _login(umg.client, "admin", "falsch")).status_code == 401
    antwort = await _login(umg.client, "admin", "falsch")
    assert antwort.status_code == 429
    assert 1 <= int(antwort.headers["retry-after"]) <= 60


async def test_login_erfolg_setzt_limit_zurueck(umg: ApiUmgebung) -> None:
    """Nach erfolgreichem Login zählt das Fenster wieder von vorn."""
    for _ in range(4):
        await _login(umg.client, "admin", "falsch")
    assert (await _login(umg.client)).status_code == 200
    for _ in range(5):
        assert (await _login(umg.client, "admin", "falsch")).status_code == 401
    assert (await _login(umg.client, "admin", "falsch")).status_code == 429


@pytest.mark.parametrize("modus", ["ohne", "ungueltig"])
async def test_session_ohne_gueltige_session_401(modus: str) -> None:
    """Ohne gültige Session antwortet die Abfrage mit 401 und Challenge."""
    umgebung = ApiUmgebung(identitaet=None)
    if modus == "ungueltig":
        umgebung.client.cookies.set("calc_session", "falsch")
    async with umgebung.client as client:
        antwort = await client.get("/api/session")
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": NOT_AUTHENTICATED_DETAIL}
    assert antwort.headers["www-authenticate"] == "Session"


async def test_session_gueltig_200(umg: ApiUmgebung) -> None:
    """Eine gültige Session liefert die aktuelle Identität."""
    antwort = await umg.client.get("/api/session")
    assert antwort.status_code == 200
    assert antwort.json() == {"user": {"name": "admin", "role": "admin"}}


async def test_logout_ohne_session_401() -> None:
    """Logout ohne Session antwortet mit 401."""
    umgebung = ApiUmgebung(identitaet=None)
    async with umgebung.client as client:
        antwort = await client.post("/api/logout", headers=CSRF_KOPF)
    assert antwort.status_code == 401


@pytest.mark.parametrize("kopf", [{}, {"X-CSRF-Token": "falsch"}], ids=["fehlt", "falsch"])
async def test_logout_ohne_gueltiges_csrf_403(umg: ApiUmgebung, kopf: dict[str, str]) -> None:
    """Logout mit gültiger Session aber fehlendem/falschem CSRF liefert 403."""
    antwort = await umg.client.post("/api/logout", headers=kopf)
    assert antwort.status_code == 403
    assert antwort.json() == {"detail": CSRF_INVALID_DETAIL}


async def test_logout_erfolg_loescht_session_und_cookies(umg: ApiUmgebung) -> None:
    """Erfolgreicher Logout löscht die Session und beide Cookies."""
    antwort = await umg.client.post("/api/logout", headers=CSRF_KOPF)
    assert antwort.status_code == 204
    assert umg.tresor.delete_aufrufe == [ROH_ID]
    for name in ("calc_session", "calc_csrf"):
        kopf = _set_cookie(antwort, name).lower()
        assert "max-age=0" in kopf or f'{name}=""' in kopf


@pytest.mark.parametrize(
    ("identitaet", "status", "detail"),
    [(None, 401, NOT_AUTHENTICATED_DETAIL), (USER_IDENT, 403, ADMIN_REQUIRED_DETAIL)],
    ids=["ohne-session", "als-user"],
)
async def test_admin_liste_auth_pflicht(
    identitaet: SessionIdentity | None, status: int, detail: str
) -> None:
    """Die Admin-Liste verlangt eine Admin-Session (401 ohne, 403 als user)."""
    umgebung = ApiUmgebung(identitaet=identitaet)
    async with umgebung.client as client:
        antwort = await client.get("/api/admin/users")
    assert antwort.status_code == status
    assert antwort.json()["detail"] == detail


async def test_admin_liste_200_ohne_passwort_hash(umg: ApiUmgebung) -> None:
    """Die Liste liefert öffentliche Felder, niemals Passwort-Hashes."""
    antwort = await umg.client.get("/api/admin/users")
    assert antwort.status_code == 200
    body = cast("dict[str, object]", antwort.json())
    eintraege = cast("list[dict[str, object]]", body["items"])
    assert len(eintraege) == 2
    for eintrag in eintraege:
        assert set(eintrag) == {"id", "username", "role", "disabled"}
    assert "$argon2id$" not in antwort.text


@pytest.mark.parametrize(
    ("methode", "pfad", "body"),
    [
        ("POST", "/api/admin/users", {"username": "neu", "password": NEU_PW, "role": "user"}),
        ("PATCH", "/api/admin/users/2", {"role": "admin"}),
        ("DELETE", "/api/admin/users/2", None),
    ],
    ids=["post", "patch", "delete"],
)
async def test_admin_schreibend_ohne_csrf_403(
    umg: ApiUmgebung, methode: str, pfad: str, body: dict[str, str] | None
) -> None:
    """Zustandsändernde Admin-Aufrufe ohne CSRF-Token liefern 403."""
    antwort = await umg.client.request(methode, pfad, json=body)
    assert antwort.status_code == 403
    assert antwort.json()["detail"] == CSRF_INVALID_DETAIL


async def test_admin_create_201_argon2id_ohne_klartext(umg: ApiUmgebung) -> None:
    """Anlegen speichert einen Argon2id-Hash und gibt kein Klartext-Passwort aus."""
    antwort = await umg.client.post(
        "/api/admin/users",
        headers=CSRF_KOPF,
        json={"username": "Neu", "password": NEU_PW, "role": "user"},
    )
    assert antwort.status_code == 201
    body = cast("dict[str, object]", antwort.json())
    assert cast(str, body["username"]).lower() == "neu"
    assert body["role"] == "user"
    assert body["disabled"] is False
    name, hashed, rolle = umg.admin.anlege_aufrufe[0]
    assert name.lower() == "neu"
    assert rolle == "user"
    assert hashed.startswith("$argon2id$")
    assert PasswordHasher().verify(hashed, NEU_PW) is True
    assert NEU_PW not in antwort.text


async def test_admin_create_doppelter_name_409(umg: ApiUmgebung) -> None:
    """Ein bereits vergebener Name liefert 409 mit exakter Meldung."""
    antwort = await umg.client.post(
        "/api/admin/users",
        headers=CSRF_KOPF,
        json={"username": "admin", "password": NEU_PW, "role": "user"},
    )
    assert antwort.status_code == 409
    assert antwort.json() == {"detail": USERNAME_TAKEN_DETAIL}


@pytest.mark.parametrize(
    "body",
    [
        {"username": "neu", "password": NEU_PW, "role": "guest"},
        {"username": "", "password": NEU_PW, "role": "user"},
        {"username": "neu", "role": "user"},
    ],
    ids=["rolle-guest", "name-leer", "pw-fehlt"],
)
async def test_admin_create_ungueltiger_body_422(umg: ApiUmgebung, body: dict[str, str]) -> None:
    """Ungültige Anlage-Bodies werden mit 422 abgewiesen."""
    antwort = await umg.client.post("/api/admin/users", headers=CSRF_KOPF, json=body)
    assert antwort.status_code == 422


async def test_admin_patch_200_loescht_sessions_des_zielnutzers(umg: ApiUmgebung) -> None:
    """Ein Rollenwechsel löscht alle Sessions des Zielnutzers."""
    antwort = await umg.client.patch(
        "/api/admin/users/2", headers=CSRF_KOPF, json={"role": "admin"}
    )
    assert antwort.status_code == 200
    assert cast("dict[str, object]", antwort.json())["role"] == "admin"
    assert 2 in umg.tresor.fuer_nutzer_aufrufe


async def test_admin_patch_leerer_body_422(umg: ApiUmgebung) -> None:
    """Ein vollständig leeres Update wird mit 422 abgewiesen."""
    antwort = await umg.client.patch("/api/admin/users/2", headers=CSRF_KOPF, json={})
    assert antwort.status_code == 422


@pytest.mark.parametrize("methode", ["PATCH", "DELETE"], ids=["patch", "delete"])
async def test_admin_unbekannte_id_404(umg: ApiUmgebung, methode: str) -> None:
    """PATCH und DELETE auf unbekannte IDs liefern 404 mit exakter Meldung."""
    body = {"role": "user"} if methode == "PATCH" else None
    antwort = await umg.client.request(
        methode, "/api/admin/users/999", headers=CSRF_KOPF, json=body
    )
    assert antwort.status_code == 404
    assert antwort.json() == {"detail": USER_NOT_FOUND_DETAIL}


@pytest.mark.parametrize(
    "body", [{"role": "user"}, {"disabled": True}], ids=["rolle-user", "deaktiviert"]
)
async def test_admin_patch_selbst_aussperrung_400(
    umg: ApiUmgebung, body: dict[str, object]
) -> None:
    """Das eigene Konto darf nicht degradiert oder deaktiviert werden."""
    antwort = await umg.client.patch("/api/admin/users/1", headers=CSRF_KOPF, json=body)
    assert antwort.status_code == 400
    assert antwort.json() == {"detail": SELF_LOCK_DETAIL}


async def test_admin_patch_eigenes_passwort_erlaubt(umg: ApiUmgebung) -> None:
    """Das eigene Passwort darf geändert werden; die Sessions werden gelöscht."""
    antwort = await umg.client.patch(
        "/api/admin/users/1", headers=CSRF_KOPF, json={"password": NEU_PW}
    )
    assert antwort.status_code == 200
    assert 1 in umg.tresor.fuer_nutzer_aufrufe
    neuer_hash = umg.admin.update_aufrufe[0][3]
    assert neuer_hash is not None
    assert neuer_hash.startswith("$argon2id$")


async def test_admin_delete_204_entfernt_konto_und_sessions(umg: ApiUmgebung) -> None:
    """Löschen entfernt Konto und Sessions des Zielnutzers."""
    antwort = await umg.client.delete("/api/admin/users/2", headers=CSRF_KOPF)
    assert antwort.status_code == 204
    assert umg.admin.delete_aufrufe == [2]
    assert 2 in umg.tresor.fuer_nutzer_aufrufe


async def test_admin_delete_eigenes_konto_400(umg: ApiUmgebung) -> None:
    """Das eigene Konto darf nicht gelöscht werden."""
    antwort = await umg.client.delete("/api/admin/users/1", headers=CSRF_KOPF)
    assert antwort.status_code == 400
    assert antwort.json() == {"detail": SELF_DELETE_DETAIL}
