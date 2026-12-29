#!/usr/bin/env python3
# Linting: ruff check tests/unit/frontend_calc_fakes.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi, httpx, pyjwt

"""Benannte Fakes für die Frontend-Berechnungs-API-Tests (TASK-61).

Das Modul bündelt die injizierbaren Attrappen (Session-Store, Aussteller,
gRPC-Client, Redis-Leser, Historien-Leser, OTel-Gateway) und den Aufbau der
Frontend-App über ASGITransport ohne Netz, Datenbank oder Redis.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

import httpx
from fastapi import FastAPI

from services.frontend.app import create_frontend_app
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth.tokens import TokenIssuer
from services.frontend.auth.users import UserRecord
from services.frontend.auth_api import SESSION_COOKIE_NAME
from services.frontend.config import FrontendSettings
from services.frontend.grpc_client import BackendGrpcClientProtocol
from services.frontend.mq_reader import CalculationResult, ResultStreamReaderProtocol
from services.frontend.otel_gateway import (
    OtelForwardResult,
    OtelGatewayProtocol,
    OtelSignal,
)
from services.frontend.recent_records import (
    RecentCalculationsReaderProtocol,
    StoredCalculation,
)

ROH_ID: Final[str] = "sitzung-roh-id-1234567890"
ROH_ID_ZWEIT: Final[str] = "sitzung-roh-id-zweit-1234567890"
CSRF_W: Final[str] = "csrf1"
CSRF_ZWEIT: Final[str] = "csrf2"
USER_IDENT: Final[SessionIdentity] = SessionIdentity(2, "user1", "user", CSRF_W)
ADMIN_IDENT: Final[SessionIdentity] = SessionIdentity(1, "admin", "admin", CSRF_W)
ZWEIT_IDENT: Final[SessionIdentity] = SessionIdentity(3, "user2", "user", CSRF_ZWEIT)
UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
UUID_FREMD: Final[str] = "123e4567-e89b-12d3-a456-426614174001"
UUID_TIMEOUT: Final[str] = "123e4567-e89b-12d3-a456-426614174002"
CREATED_AT_WERT: Final[str] = "2026-12-28T10:00:00Z"
TRACEPARENT_WERT: Final[str] = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
CALC_BODY: Final[dict[str, str]] = {"operand_a": "12.5", "operator": "+", "operand_b": "4"}
CSRF_KOPF: Final[dict[str, str]] = {"X-CSRF-Token": CSRF_W}

OK_ERGEBNIS: Final[CalculationResult] = CalculationResult(
    status="ok",
    calculation_id=UUID_BEISPIEL,
    operand_a="12.5",
    operator="+",
    operand_b="4",
    result="16.5",
    created_at=CREATED_AT_WERT,
    traceparent=TRACEPARENT_WERT,
)
ERROR_ERGEBNIS: Final[CalculationResult] = CalculationResult(
    status="error",
    error_code="INTERNAL_ERROR",
    detail="Berechnung fehlgeschlagen.",
    traceparent=TRACEPARENT_WERT,
)
EIGEN_ZEILE: Final[StoredCalculation] = StoredCalculation(
    UUID_BEISPIEL, "12.5", "+", "4", "16.5", CREATED_AT_WERT, "2", "done"
)
FREMD_ZEILE: Final[StoredCalculation] = StoredCalculation(
    UUID_FREMD, "8", "*", "2", "16", CREATED_AT_WERT, "9", "done"
)
FREMD_ERROR_ZEILE: Final[StoredCalculation] = StoredCalculation(
    UUID_FREMD, "8", "/", "0", "", CREATED_AT_WERT, "9", "error"
)
FREMD_TIMEOUT_ZEILE: Final[StoredCalculation] = StoredCalculation(
    UUID_TIMEOUT, "8", "-", "2", "", CREATED_AT_WERT, "9", "timeout"
)

_ECHTER_ISSUER: Final[TokenIssuer] = TokenIssuer()


class FakeLeereNutzer:
    """Benanntes Lese-Repository ohne Konten (die API nutzt nur die Session)."""

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Es gibt keine Nutzer."""
        return None

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Es gibt keine Nutzer."""
        return None


class FakeLeereAdmin:
    """Benanntes Admin-Repository ohne Konten."""

    async def create(self, username: str, password_hash: str, role: str) -> UserRecord | None:
        """Es wird nichts angelegt."""
        return None

    async def list_all(self) -> list[UserRecord]:
        """Es gibt keine Nutzer."""
        return []

    async def update(
        self,
        user_id: int,
        *,
        role: str | None = None,
        disabled: bool | None = None,
        password_hash: str | None = None,
        conn: object | None = None,
    ) -> UserRecord | None:
        """Es gibt nichts zu ändern."""
        return None

    async def delete(self, user_id: int, *, conn: object | None = None) -> bool:
        """Es gibt nichts zu löschen."""
        return False


class FakeZustandsPruefer:
    """Benannte Health-Probe: meldet immer Gesundheit."""

    async def is_healthy(self) -> bool:
        """Meldet immer Gesundheit."""
        return True


class FakeSitzungsTresor:
    """Benannter Session-Store: löst feste rohe IDs zu Identitäten auf."""

    def __init__(self, sitzungen: dict[str, SessionIdentity]) -> None:
        """Initialisiert den Store mit der Zuordnung rohe ID zu Identität."""
        self._sitzungen = sitzungen

    async def create(self, user_id: int, role: str) -> tuple[str, str]:
        """In den Berechnungs-Tests nicht genutzt."""
        raise AssertionError("create darf hier nicht aufgerufen werden.")

    async def get(self, raw_id: str) -> SessionIdentity | None:
        """Liefert die Identität nur für eine bekannte rohe ID."""
        return self._sitzungen.get(raw_id)

    async def delete(self, raw_id: str) -> None:
        """In den Berechnungs-Tests nicht genutzt."""

    async def delete_for_user(self, user_id: int, *, conn: object | None = None) -> None:
        """In den Berechnungs-Tests nicht genutzt."""

    async def purge_expired(self) -> None:
        """In den Berechnungs-Tests nicht genutzt."""

    async def validate_csrf(self, header_value: str | None, session: SessionIdentity) -> bool:
        """Vergleicht den Header mit dem Secret der Session."""
        return header_value == session.csrf_secret


class FakeProtokollIssuer:
    """Benannter Aussteller: protokolliert issue-Aufrufe und signiert echt."""

    def __init__(self) -> None:
        """Initialisiert das Aufrufprotokoll und das geteilte Signiermaterial."""
        self.issue_aufrufe: list[dict[str, str | None]] = []
        self.tokens: list[str] = []

    @property
    def issuer(self) -> str:
        """Der stabile Issuer des echten Ausstellers."""
        return _ECHTER_ISSUER.issuer

    @property
    def kid(self) -> str:
        """Die Schlüssel-ID des echten Ausstellers."""
        return _ECHTER_ISSUER.kid

    @property
    def ttl_seconds(self) -> int:
        """Die Lebensdauer des echten Ausstellers."""
        return _ECHTER_ISSUER.ttl_seconds

    def issue(
        self,
        *,
        subject: str,
        name: str,
        role: str,
        audience: str,
        scope: str | None = None,
    ) -> str:
        """Protokolliert die Claims und stellt ein echt signiertes JWT aus."""
        self.issue_aufrufe.append(
            {"subject": subject, "name": name, "role": role, "audience": audience, "scope": scope}
        )
        ausgestellt = _ECHTER_ISSUER.issue(
            subject=subject, name=name, role=role, audience=audience, scope=scope
        )
        self.tokens.append(ausgestellt)
        return ausgestellt

    def verify_access_token(self, token: str, *, audience: str) -> dict[str, object]:
        """Prüft das Token mit dem echten Aussteller."""
        return _ECHTER_ISSUER.verify_access_token(token, audience=audience)

    def jwks(self) -> dict[str, object]:
        """Liefert die JWKS des echten Ausstellers."""
        return _ECHTER_ISSUER.jwks()


@dataclass(frozen=True)
class SubmitAufruf:
    """Ein protokollierter gRPC-Submit-Aufruf der API-Tests."""

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str
    authorization: str


class FakeBackendGrpc:
    """Benannter gRPC-Client: protokolliert Submit und wirft optionale Fehler."""

    def __init__(self, fehler: Exception | None = None) -> None:
        """Initialisiert den Client mit optionalem Fehler."""
        self.fehler = fehler
        self.aufrufe: list[SubmitAufruf] = []

    async def submit(
        self,
        *,
        calculation_id: str,
        operand_a: str,
        operator: str,
        operand_b: str,
        authorization: str,
    ) -> None:
        """Protokolliert den Auftrag und wirft den konfigurierten Fehler."""
        self.aufrufe.append(
            SubmitAufruf(calculation_id, operand_a, operator, operand_b, authorization)
        )
        if self.fehler is not None:
            raise self.fehler


class FakeResultStream:
    """Benannter Redis-Leser: liefert ein festes Ergebnis oder einen Fehler."""

    def __init__(
        self, ergebnis: CalculationResult | None = None, fehler: Exception | None = None
    ) -> None:
        """Initialisiert den Leser mit Ergebnis und optionalem Fehler."""
        self.ergebnis = ergebnis if ergebnis is not None else OK_ERGEBNIS
        self.fehler = fehler
        self.aufrufe: list[tuple[str, int]] = []

    async def consume(self, calculation_id: str, timeout_ms: int) -> CalculationResult:
        """Protokolliert den Abruf; Erfolgs-Ergebnisse tragen die angefragte ID."""
        self.aufrufe.append((calculation_id, timeout_ms))
        if self.fehler is not None:
            raise self.fehler
        if self.ergebnis.status == "ok":
            return replace(self.ergebnis, calculation_id=calculation_id)
        return self.ergebnis


class FakeRecentCalculations:
    """Benannter Historien-Leser: protokolliert alle drei Lesezugriffe."""

    def __init__(
        self,
        zeilen: list[StoredCalculation] | None = None,
        einzel: dict[str, StoredCalculation] | None = None,
        fehler: Exception | None = None,
    ) -> None:
        """Initialisiert den Leser mit Zeilen, Einzelabrufen und optionalem Fehler."""
        self.zeilen = zeilen if zeilen is not None else []
        self.einzel = einzel if einzel is not None else {}
        self.fehler = fehler
        self.owner_aufrufe: list[tuple[str, int]] = []
        self.union_aufrufe: list[tuple[int, int]] = []
        self.fetch_aufrufe: list[str] = []

    async def list_recent_for_owner(self, owner_sub: str, limit: int) -> list[StoredCalculation]:
        """Protokolliert den Owner-Abruf und filtert nach Eigentümer."""
        self.owner_aufrufe.append((owner_sub, limit))
        if self.fehler is not None:
            raise self.fehler
        return [zeile for zeile in self.zeilen if zeile.owner_sub == owner_sub][:limit]

    async def list_recent_union(
        self, limit_per_owner: int, max_total: int
    ) -> list[StoredCalculation]:
        """Protokolliert den Union-Abruf und liefert die Zeilen bis max_total."""
        self.union_aufrufe.append((limit_per_owner, max_total))
        if self.fehler is not None:
            raise self.fehler
        return self.zeilen[:max_total]

    async def fetch_by_id(self, calculation_id: str) -> StoredCalculation | None:
        """Protokolliert den Einzelabruf und liefert die hinterlegte Zeile."""
        self.fetch_aufrufe.append(calculation_id)
        if self.fehler is not None:
            raise self.fehler
        return self.einzel.get(calculation_id)


@dataclass(frozen=True)
class GatewayAufruf:
    """Ein protokollierter OTel-Forward-Aufruf der API-Tests."""

    signal: OtelSignal
    body: bytes
    content_type: str
    session: SessionIdentity


class FakeOtelGateway:
    """Benanntes OTel-Gateway: protokolliert Forward und reicht fest durch."""

    def __init__(
        self, ergebnis: OtelForwardResult | None = None, fehler: Exception | None = None
    ) -> None:
        """Initialisiert das Gateway mit Antwort und optionalem Fehler."""
        self.ergebnis = ergebnis if ergebnis is not None else OtelForwardResult(200, b"{}", None)
        self.fehler = fehler
        self.aufrufe: list[GatewayAufruf] = []

    async def forward(
        self, signal: OtelSignal, body: bytes, content_type: str, session: SessionIdentity
    ) -> OtelForwardResult:
        """Protokolliert die Weiterleitung und liefert die feste Antwort."""
        self.aufrufe.append(GatewayAufruf(signal, body, content_type, session))
        if self.fehler is not None:
            raise self.fehler
        return self.ergebnis


class BerechnungsUmgebung:
    """Bündelt Client und Fakes eines Berechnungs-API-Testfalls."""

    def __init__(
        self,
        identitaet: SessionIdentity | None = USER_IDENT,
        settings: FrontendSettings | None = None,
        grpc: FakeBackendGrpc | None = None,
        reader: FakeResultStream | None = None,
        recent: FakeRecentCalculations | None = None,
        gateway: FakeOtelGateway | None = None,
        sitzungen: dict[str, SessionIdentity] | None = None,
    ) -> None:
        """Baut die App mit vollständig injizierten Fakes und setzt das Cookie."""
        if sitzungen is not None:
            self.tresor = FakeSitzungsTresor(sitzungen)
        elif identitaet is not None:
            self.tresor = FakeSitzungsTresor({ROH_ID: identitaet})
        else:
            self.tresor = FakeSitzungsTresor({})
        self.issuer = FakeProtokollIssuer()
        self.grpc = grpc if grpc is not None else FakeBackendGrpc()
        self.reader = reader if reader is not None else FakeResultStream()
        self.recent = recent if recent is not None else FakeRecentCalculations()
        self.gateway = gateway if gateway is not None else FakeOtelGateway()
        app = create_frontend_app(
            settings=settings if settings is not None else FrontendSettings(),
            user_repository=FakeLeereNutzer(),
            admin_repository=FakeLeereAdmin(),
            session_store=self.tresor,
            token_issuer=self.issuer,
            health_probe=FakeZustandsPruefer(),
            grpc_client=self.grpc,
            result_reader=self.reader,
            recent_reader=self.recent,
            otel_gateway=self.gateway,
        )
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        )
        if identitaet is not None:
            self.client.cookies.set(SESSION_COOKIE_NAME, ROH_ID)


def app_ohne_dienst(dienst: str) -> FastAPI:
    """Baut die App mit Fakes; genau der genannte Dienst bleibt ``None``."""
    grpc_client: BackendGrpcClientProtocol | None = FakeBackendGrpc()
    result_reader: ResultStreamReaderProtocol | None = FakeResultStream()
    recent_reader: RecentCalculationsReaderProtocol | None = FakeRecentCalculations()
    otel_gateway: OtelGatewayProtocol | None = FakeOtelGateway()
    if dienst == "grpc_client":
        grpc_client = None
    elif dienst == "result_reader":
        result_reader = None
    elif dienst == "recent_reader":
        recent_reader = None
    else:
        otel_gateway = None
    return create_frontend_app(
        settings=FrontendSettings(),
        user_repository=FakeLeereNutzer(),
        admin_repository=FakeLeereAdmin(),
        session_store=FakeSitzungsTresor({ROH_ID: USER_IDENT}),
        token_issuer=FakeProtokollIssuer(),
        health_probe=FakeZustandsPruefer(),
        grpc_client=grpc_client,
        result_reader=result_reader,
        recent_reader=recent_reader,
        otel_gateway=otel_gateway,
    )


def client_fuer(app: FastAPI) -> httpx.AsyncClient:
    """Baut einen netzfreien ASGI-Client mit gültigem Session-Cookie."""
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    client.cookies.set(SESSION_COOKIE_NAME, ROH_ID)
    return client
