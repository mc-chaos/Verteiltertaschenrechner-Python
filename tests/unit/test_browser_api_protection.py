#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_browser_api_protection.py
# Testing: pytest tests/unit/test_browser_api_protection.py
# Frameworks: ruff, pytest
"""Unit-Tests für den Schutz der Browser-API: Session, CSRF und per-User-Historie.

Die Tests injizieren ausschließlich Fakes für Session-Store, Nutzer-Repository,
Historien-Reader, Token-Aussteller, SOAP-Client und MQ-Reader in
``create_frontend_app``; es gibt keinen echten Datenbank- oder Netzwerkzugriff.
"""

from __future__ import annotations

import hmac
import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.users import UserRecord
from services.frontend.config import FrontendSettings
from services.frontend.recent_records import RecentCalculationsReaderProtocol
from services.shared.models import CalculationRecord, SubmitCalculationCommand

_SESSION_COOKIE = "calc_session"
_CSRF_SECRET = "csrf-secret"
_DEFAULT_USER_ID = 7
_RESULT_ID = UUID("00000000-0000-4000-8000-000000000001")
_CALCULATE_PAYLOAD = {"operand_a": "12.5", "operator": "*", "operand_b": "4"}


def _settings() -> FrontendSettings:
    """Erzeugt Testeinstellungen ohne Relay, Export und Instrumentierung."""
    return FrontendSettings(
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
    )


def _record(calculation_id: UUID) -> CalculationRecord:
    """Erzeugt einen gültigen Berechnungsdatensatz für Fakes."""
    return CalculationRecord(
        calculation_id=calculation_id,
        operand_a="12.5",
        operator="*",
        operand_b="4",
        result="50",
        created_at="2026-01-01T00:00:00+00:00",
    )


def _identity(
    *,
    user_id: int = _DEFAULT_USER_ID,
    role: str = "admin",
    csrf_secret: str = _CSRF_SECRET,
) -> SessionIdentity:
    """Erzeugt eine geprüfte Session-Identität."""
    return SessionIdentity(user_id=user_id, role=role, csrf_secret=csrf_secret)


def _user(
    *,
    user_id: int = _DEFAULT_USER_ID,
    username: str = "ada",
    role: str = "admin",
) -> UserRecord:
    """Erzeugt einen aktiven Nutzer-Datensatz."""
    return UserRecord(
        user_id=user_id,
        username=username,
        role=role,
        password_hash="",
        disabled=False,
    )


class FakeUserRepository:
    """Ersatz für ``UserRepository`` mit aufgezeichneten Zugriffen."""

    def __init__(self, records: Sequence[UserRecord] | None = None) -> None:
        """Indiziert die Nutzer nach Name und ID."""
        entries = list(records or [])
        self._by_name = {record.username: record for record in entries}
        self._by_id = {record.user_id: record for record in entries}
        self.username_calls: list[str] = []
        self.id_calls: list[int] = []

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Zeichnet den Suchnamen auf und liefert den Nutzer oder ``None``."""
        self.username_calls.append(username)
        return self._by_name.get(username)

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Zeichnet die ID auf und liefert den Nutzer oder ``None``."""
        self.id_calls.append(user_id)
        return self._by_id.get(user_id)


class FakeSessionStore:
    """Ersatz für ``SessionStore`` inklusive CSRF-Prüfung."""

    def __init__(self, identity: SessionIdentity | None = None) -> None:
        """Speichert die Identität, die ``get`` zurückliefert."""
        self.identity = identity
        self.get_calls: list[str] = []
        self.deleted: list[str] = []
        self.csrf_checks: list[tuple[str | None, str]] = []

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """Liefert feste Cookie-Werte (in diesen Tests nicht benötigt)."""
        del user_id, role
        return "raw-session", _CSRF_SECRET

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Zeichnet den Cookie-Wert auf und liefert die vorbereitete Identität."""
        self.get_calls.append(raw_id)
        return self.identity

    async def delete(self, raw_id: str) -> None:
        """Zeichnet das Löschen einer Session auf."""
        self.deleted.append(raw_id)

    async def delete_for_user(self, user_id: int) -> None:
        """Zeichnet das Löschen aller Sessions eines Nutzers auf."""
        del user_id

    def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Prüft den Header zeitkonstant gegen das CSRF-Secret der Session."""
        self.csrf_checks.append((header_value, session.csrf_secret))
        if header_value is None:
            return False
        return hmac.compare_digest(header_value, session.csrf_secret)


class FakeRecentReader:
    """Ersatz für ``RecentCalculationsReader`` mit aufgezeichneten Aufrufen."""

    def __init__(
        self,
        records: list[CalculationRecord] | None = None,
        *,
        by_id: CalculationRecord | None = None,
    ) -> None:
        """Speichert Historie, Einzelabruf-Ergebnis und Aufrufprotokolle."""
        self.records = records or []
        self.by_id = by_id
        self.latest_ten_calls = 0
        self.history_calls: list[tuple[str, str]] = []
        self.by_id_calls: list[tuple[UUID | str, str, str]] = []
        self.ping_calls = 0

    async def fetch_latest_ten(self) -> list[CalculationRecord]:
        """Zählt den Alt-Abruf und liefert die vorbereitete Historie."""
        self.latest_ten_calls += 1
        return self.records

    async def fetch_history(self, role: str, owner_sub: str) -> list[CalculationRecord]:
        """Zeichnet Rolle und Owner auf und liefert die vorbereitete Historie."""
        self.history_calls.append((role, owner_sub))
        return self.records

    async def fetch_by_id(
        self,
        calculation_id: UUID | str,
        role: str,
        owner_sub: str,
    ) -> CalculationRecord | None:
        """Zeichnet den Einzelabruf auf und liefert den vorbereiteten Datensatz."""
        self.by_id_calls.append((calculation_id, role, owner_sub))
        return self.by_id

    async def ping(self) -> bool:
        """Meldet eine erreichbare Datenbank."""
        self.ping_calls += 1
        return True


class FakeSoapClient:
    """Ersatz für ``BackendSoapClient`` mit aufgezeichneten Aufträgen."""

    def __init__(self) -> None:
        """Initialisiert die Aufrufprotokolle."""
        self.commands: list[SubmitCalculationCommand] = []
        self.bearer_tokens: list[str] = []

    async def submit_calculation(
        self,
        cmd: SubmitCalculationCommand,
        bearer_token: str,
    ) -> None:
        """Zeichnet Auftrag und Bearer-Token auf."""
        self.commands.append(cmd)
        self.bearer_tokens.append(bearer_token)


class FakeMqReader:
    """Ersatz für ``ResultStreamReader`` inklusive Readiness-Ping."""

    def __init__(self) -> None:
        """Initialisiert das Aufrufprotokoll."""
        self.calls: list[tuple[UUID, int]] = []

    async def await_result(
        self,
        calculation_id: UUID,
        timeout_ms: int = 5000,
    ) -> CalculationRecord:
        """Zeichnet den Abruf auf und liefert einen passenden Datensatz."""
        self.calls.append((calculation_id, timeout_ms))
        return _record(calculation_id)

    async def ping(self) -> bool:
        """Meldet ein erreichbares Redis."""
        return True


class FakeTokenIssuer:
    """Ersatz für den lokalen Token-Aussteller."""

    def __init__(self) -> None:
        """Initialisiert das Aufrufprotokoll."""
        self.issued: list[dict[str, Any]] = []

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Zeichnet die Token-Parameter auf und liefert ein Platzhalter-Token."""
        self.issued.append(
            {
                "subject": subject,
                "name": name,
                "role": role,
                "audience": audience,
                "scope": scope,
            }
        )
        return "test-bearer-token"

    def jwks(self) -> dict[str, Any]:
        """Liefert eine leere JWKS."""
        return {"keys": []}


def _make_app(
    *,
    recent: FakeRecentReader | None = None,
    session_store: FakeSessionStore | None = None,
    user_repository: FakeUserRepository | None = None,
    soap: FakeSoapClient | None = None,
    mq: FakeMqReader | None = None,
    token_issuer: FakeTokenIssuer | None = None,
) -> FastAPI:
    """Baut eine App mit ausschließlich injizierten Fakes."""
    return create_frontend_app(
        settings=_settings(),
        soap_client=soap if soap is not None else FakeSoapClient(),
        mq_reader=mq if mq is not None else FakeMqReader(),
        recent_reader=recent if recent is not None else FakeRecentReader(),
        user_repository=(
            user_repository if user_repository is not None else FakeUserRepository([_user()])
        ),
        session_store=(
            session_store if session_store is not None else FakeSessionStore(_identity())
        ),
        token_issuer=token_issuer if token_issuer is not None else FakeTokenIssuer(),
    )


def _client(
    app: FastAPI,
    *,
    authenticated: bool = True,
    csrf: str | None = _CSRF_SECRET,
) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client mit optionaler Session und CSRF-Header."""
    transport = httpx.ASGITransport(app=app)
    cookies = {_SESSION_COOKIE: "raw-session"} if authenticated else None
    headers = {"X-CSRF-Token": csrf} if csrf is not None else {}
    return httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies=cookies,
        headers=headers,
    )


# ---------------------------------------------------------------------------
# POST /api/calculate: Session und CSRF
# ---------------------------------------------------------------------------


async def test_calculate_without_session_is_unauthorized() -> None:
    """Ohne Session-Cookie antwortet ``/api/calculate`` mit 401 und Challenge."""
    soap = FakeSoapClient()
    store = FakeSessionStore(identity=None)
    app = _make_app(soap=soap, session_store=store)

    async with _client(app, authenticated=False) as client:
        response = await client.post("/api/calculate", json=_CALCULATE_PAYLOAD)

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert soap.commands == []
    assert store.csrf_checks == []


@pytest.mark.parametrize("header_value", [None, "", "falsch", _CSRF_SECRET + " "])
async def test_calculate_with_missing_or_wrong_csrf_is_forbidden(
    header_value: str | None,
) -> None:
    """Fehlender oder falscher ``X-CSRF-Token`` ergibt 403 ohne Berechnung."""
    soap = FakeSoapClient()
    store = FakeSessionStore(_identity(csrf_secret=_CSRF_SECRET))
    app = _make_app(soap=soap, session_store=store)

    async with _client(app, csrf=header_value) as client:
        response = await client.post("/api/calculate", json=_CALCULATE_PAYLOAD)

    assert response.status_code == 403
    assert soap.commands == []
    assert store.csrf_checks == [(header_value, _CSRF_SECRET)]


async def test_calculate_rejects_csrf_header_from_another_session_secret() -> None:
    """Der Header muss zum CSRF-Secret der konkreten Session passen."""
    soap = FakeSoapClient()
    store = FakeSessionStore(_identity(csrf_secret="session-spezifisch"))
    app = _make_app(soap=soap, session_store=store)

    async with _client(app, csrf=_CSRF_SECRET) as client:
        response = await client.post("/api/calculate", json=_CALCULATE_PAYLOAD)

    assert response.status_code == 403
    assert soap.commands == []


async def test_calculate_with_valid_csrf_runs_calculation() -> None:
    """Mit gültigem CSRF-Token läuft die Berechnung wie bisher durch."""
    soap = FakeSoapClient()
    mq = FakeMqReader()
    store = FakeSessionStore(_identity(csrf_secret="session-spezifisch"))
    app = _make_app(soap=soap, mq=mq, session_store=store)

    async with _client(app, csrf="session-spezifisch") as client:
        response = await client.post("/api/calculate", json=_CALCULATE_PAYLOAD)

    assert response.status_code == 200
    assert len(soap.commands) == 1
    assert mq.calls == [(soap.commands[0].calculation_id, 5000)]
    assert store.csrf_checks == [("session-spezifisch", "session-spezifisch")]


# ---------------------------------------------------------------------------
# GET /api/history: Session und Rollen-Parameter
# ---------------------------------------------------------------------------


async def test_history_without_session_is_unauthorized() -> None:
    """Ohne Session-Cookie antwortet ``/api/history`` mit 401 und Challenge."""
    recent = FakeRecentReader([_record(uuid4())])
    app = _make_app(recent=recent)

    async with _client(app, authenticated=False) as client:
        response = await client.get("/api/history")

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert recent.history_calls == []


@pytest.mark.parametrize(
    ("user_id", "role"),
    [(42, "user"), (1, "admin")],
    ids=["user", "admin"],
)
async def test_history_passes_session_role_and_owner_to_reader(
    user_id: int,
    role: str,
) -> None:
    """Der Endpunkt liefert die Reader-Historie und reicht Rolle sowie Owner durch."""
    records = [_record(uuid4()), _record(uuid4())]
    recent = FakeRecentReader(records)
    store = FakeSessionStore(_identity(user_id=user_id, role=role))
    app = _make_app(recent=recent, session_store=store)

    async with _client(app) as client:
        response = await client.get("/api/history")

    assert response.status_code == 200
    assert response.json() == {"items": [record.model_dump(mode="json") for record in records]}
    assert recent.history_calls == [(role, str(user_id))]
    assert recent.latest_ten_calls == 0


# ---------------------------------------------------------------------------
# GET /api/results/{result_id}
# ---------------------------------------------------------------------------


async def test_result_without_session_is_unauthorized() -> None:
    """Ohne Session-Cookie antwortet ``/api/results/{id}`` mit 401 und Challenge."""
    recent = FakeRecentReader()
    app = _make_app(recent=recent)

    async with _client(app, authenticated=False) as client:
        response = await client.get(f"/api/results/{_RESULT_ID}")

    assert response.status_code == 401
    assert response.headers.get("www-authenticate")
    assert recent.by_id_calls == []


async def test_result_with_invalid_uuid_is_422() -> None:
    """Ein Pfadparameter, der keine UUID ist, wird mit 422 abgewiesen."""
    recent = FakeRecentReader()
    app = _make_app(recent=recent)

    async with _client(app) as client:
        response = await client.get("/api/results/keine-uuid")

    assert response.status_code == 422
    assert recent.by_id_calls == []


async def test_result_returns_record_and_passes_identity_to_reader() -> None:
    """Ein sichtbarer Eintrag wird als ``CalculationRecord`` zurückgegeben."""
    record = _record(_RESULT_ID)
    recent = FakeRecentReader(by_id=record)
    store = FakeSessionStore(_identity(user_id=42, role="user"))
    app = _make_app(recent=recent, session_store=store)

    async with _client(app) as client:
        response = await client.get(f"/api/results/{_RESULT_ID}")

    assert response.status_code == 200
    assert response.json() == record.model_dump(mode="json")
    assert recent.by_id_calls == [(_RESULT_ID, "user", "42")]


async def test_result_unknown_foreign_and_foreign_timeout_are_indistinguishable() -> None:
    """Unbekannt, fremd und fremder Timeout liefern dieselbe 404-Antwort.

    Der Reader gibt in allen drei Fällen ``None`` zurück; die API darf die Fälle
    daher weder am Statuscode noch am Antwortkörper unterscheiden.
    """
    recent = FakeRecentReader(by_id=None)
    app = _make_app(recent=recent)

    async with _client(app) as client:
        responses = [
            await client.get(f"/api/results/{uuid4()}")
            for _ in ("unbekannt", "fremd", "fremder-timeout")
        ]

    assert [response.status_code for response in responses] == [404, 404, 404]
    # Jede Anfrage muss den Reader befragt haben; ein 404 allein wegen der
    # fehlenden Route wäre keine einheitliche Sichtbarkeitsentscheidung.
    assert len(recent.by_id_calls) == 3
    bodies = {json.dumps(response.json(), sort_keys=True) for response in responses}
    assert len(bodies) == 1
    detail = responses[0].json().get("detail")
    assert isinstance(detail, str)
    assert detail


# ---------------------------------------------------------------------------
# RecentCalculationsReaderProtocol
# ---------------------------------------------------------------------------


class _LegacyReader:
    """Reader mit dem alten Vertrag (nur letzte zehn Einträge und Ping)."""

    async def fetch_latest_ten(self) -> list[CalculationRecord]:
        """Liefert keine Einträge."""
        return []

    async def ping(self) -> bool:
        """Meldet eine erreichbare Datenbank."""
        return True


class _FullReader:
    """Reader mit dem erweiterten Vertrag inklusive Historie und Einzelabruf."""

    async def fetch_latest_ten(self) -> list[CalculationRecord]:
        """Liefert keine Einträge."""
        return []

    async def fetch_history(self, role: str, owner_sub: str) -> list[CalculationRecord]:
        """Liefert keine Einträge."""
        del role, owner_sub
        return []

    async def fetch_by_id(
        self,
        calculation_id: UUID | str,
        role: str,
        owner_sub: str,
    ) -> CalculationRecord | None:
        """Liefert keinen Eintrag."""
        del calculation_id, role, owner_sub
        return None

    async def ping(self) -> bool:
        """Meldet eine erreichbare Datenbank."""
        return True


def test_protocol_requires_history_and_single_record_methods() -> None:
    """Das Protokoll verlangt ``fetch_history`` und ``fetch_by_id``."""
    assert isinstance(_FullReader(), RecentCalculationsReaderProtocol)
    assert not isinstance(_LegacyReader(), RecentCalculationsReaderProtocol)
