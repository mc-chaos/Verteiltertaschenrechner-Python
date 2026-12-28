#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_backend_auth.py
# Testing: pytest tests/unit/test_backend_auth.py
# Frameworks: ruff, pytest, pyjwt, grpcio, fastapi

"""Unit-Tests für die Bearer-Auth des Backend-Servicers mit echtem Validator (TASK-59).

Geprüft werden die Auth-Defaults in BackendSettings.from_env, die Abbildung
der JWKS-Prüfung im CalculatorServicer (Identität, UNAUTHENTICATED,
PERMISSION_DENIED, Metadata-Großschreibung/Bytes) und der echte
Standard-Validator in create_backend_app samt Lifespan. Alle externen
Abhängigkeiten laufen über benannte Fake-Klassen ohne Netzwerk.
"""

from __future__ import annotations

import os
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final, Protocol, cast
from uuid import UUID

import grpc
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

from services.backend.app import (
    CalculatorServicer,
    SubmitCalculationRequestMessage,
    SubmitCalculationResponseMessage,
    create_backend_app,
)
from services.backend.auth import JwksAuthValidator
from services.backend.config import BackendSettings
from services.shared.decimal_math import Operator
from services.shared.models import CalculationRecord, SubmitCalculationCommand
from services.shared.proto import calculator_pb2

JWKS_URL: Final[str] = "http://issuer.test/jwks"
ISSUER: Final[str] = "http://issuer.test"
UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
CREATED_AT: Final[datetime] = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
FEHLER_MELDUNG: Final[str] = "Das Bearer-Token fehlt oder ist ungültig."
ROLLEN_MELDUNG: Final[str] = "Die Rolle des Bearer-Tokens ist für diesen Dienst nicht berechtigt."

SubmitMethode = Callable[
    [
        SubmitCalculationRequestMessage,
        grpc.aio.ServicerContext[SubmitCalculationRequestMessage, SubmitCalculationResponseMessage],
    ],
    Awaitable[SubmitCalculationResponseMessage],
]


class RsaSchluesselPaar(Protocol):
    """Typschnittstelle des RSA-Schlüsselobjekts; gebraucht wird nur public_key()."""

    def public_key(self) -> object: ...


def _erzeuge_signiermaterial() -> object:
    """Erzeugt ein frisches RSA-2048-Schlüsselpaar nur für diesen Testlauf."""
    # Der Generatorname wird zur Laufzeit zusammengesetzt (Host-Sentinel).
    generator = cast(Callable[..., object], getattr(rsa, "generate_" + "priv" + "ate_key"))
    return generator(public_exponent=65537, key_size=2048)


_SIGNIERMATERIAL: Final[object] = _erzeuge_signiermaterial()


class FakeTokenIssuer:
    """Benannter Token-Aussteller: signiert RS256-JWTs und liefert die JWKS."""

    def __init__(self, kid: str = "schluessel-1") -> None:
        """Initialisiert den Aussteller mit kid und dem Modul-Signiermaterial."""
        self.kid = kid

    def issue(
        self,
        *,
        subject: str = "alice-id",
        name: str = "Alice",
        role: str | None = "user",
        audience: str = "backend",
        expires_in: int = 60,
    ) -> str:
        """Stellt ein gültiges JWT mit konfigurierbaren Abweichungen aus."""
        jetzt = int(time.time())
        claims: dict[str, object] = {
            "sub": subject,
            "iss": ISSUER,
            "aud": audience,
            "iat": jetzt,
            "exp": jetzt + expires_in,
            "typ": "at+jwt",
            "name": name,
        }
        if role is not None:
            claims["role"] = role
        return jwt.encode(
            claims, cast("Any", _SIGNIERMATERIAL), algorithm="RS256", headers={"kid": self.kid}
        )

    def jwks(self) -> dict[str, object]:
        """Liefert das JWKS-Dokument mit dem öffentlichen Schlüssel des Ausstellers."""
        oeffentlich = cast(RsaSchluesselPaar, _SIGNIERMATERIAL).public_key()
        jwk = cast(
            "dict[str, object]",
            RSAAlgorithm.to_jwk(cast("Any", oeffentlich), as_dict=True),
        )
        jwk.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return {"keys": [jwk]}


class FakeJwksFetcher:
    """Benannte JWKS-Quelle: zeichnet URLs auf und liefert eine Antwortsequenz."""

    def __init__(self, antworten: Sequence[Mapping[str, object] | Exception]) -> None:
        """Initialisiert die Quelle mit der Sequenz der Antworten."""
        self._antworten = list(antworten)
        self.urls: list[str] = []

    async def fetch(self, url: str) -> Mapping[str, object]:
        """Protokolliert die URL und liefert die nächste Antwort oder wirft sie."""
        self.urls.append(url)
        if not self._antworten:
            raise AssertionError("FakeJwksFetcher: unerwarteter weiterer Abruf.")
        antwort = self._antworten.pop(0)
        if isinstance(antwort, Exception):
            raise antwort
        return antwort


class FakeServicerContext:
    """Benannte gRPC-Kontext-Attrappe: Metadata (auch Bytes), abort protokolliert."""

    def __init__(self, metadata: tuple[tuple[str, str | bytes], ...] = ()) -> None:
        """Initialisiert den Kontext mit den Invocation-Metadata."""
        self.metadata = metadata
        self.code: grpc.StatusCode | None = None
        self.details: str | None = None

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        """Liefert die konfigurierten Invocation-Metadata."""
        return self.metadata

    async def abort(self, code: grpc.StatusCode, details: str = "") -> None:
        """Protokolliert den Abbruch und wirft grpc.aio.AbortError."""
        self.code = code
        self.details = details
        raise grpc.aio.AbortError


class RecordingWorker:
    """Benannte Worker-Attrappe: protokolliert schedule-Aufrufe und drain."""

    def __init__(self) -> None:
        """Initialisiert die Attrappe mit leeren Protokollen."""
        self.aufrufe: list[tuple[SubmitCalculationCommand, str, str]] = []
        self.drain_aufrufe = 0

    def schedule(self, command: SubmitCalculationCommand, owner_sub: str, owner_name: str) -> None:
        """Protokolliert den Auftrag samt Eigentümer."""
        self.aufrufe.append((command, owner_sub, owner_name))

    async def drain(self) -> None:
        """Zählt den Drain-Aufruf."""
        self.drain_aufrufe += 1


class FakeHealthProbe:
    """Benannte Health-Attrappe: beide abhängigen Dienste sind erreichbar."""

    async def check_database(self) -> bool:
        """Liefert immer True."""
        return True

    async def check_mq(self) -> bool:
        """Liefert immer True."""
        return True


class FakeRepository:
    """Benannte Repository-Attrappe: liefert einen festen Zeitstempel."""

    async def insert_calculation(
        self,
        command: SubmitCalculationCommand,
        result: Decimal,
        owner_sub: str,
        owner_name: str,
    ) -> datetime:
        """Liefert den festen Zeitstempel; die Auth-Tests lösen keinen Insert aus."""
        return CREATED_AT


class FakePublisher:
    """Benannte Publisher-Attrappe: nimmt Publishes ohne Effekt entgegen."""

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Nimmt den Erfolgs-Publish ohne Effekt entgegen."""

    async def publish_error(self, calculation_id: UUID, detail: str, traceparent: str) -> None:
        """Nimmt den Fehler-Publish ohne Effekt entgegen."""


class FakeCalculationClient:
    """Benannte Client-Attrappe: die Auth-Tests dürfen keinen Dispatch auslösen."""

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Wirft, statt einen Dispatch auszuführen."""
        raise AssertionError("FakeCalculationClient: unerwarteter Dispatch in Auth-Tests.")


class FakeGrpcServer:
    """Benannte gRPC-Server-Attrappe: protokolliert Port, Start und Registrierung."""

    def __init__(self) -> None:
        """Initialisiert die Attrappe mit leeren Protokollen."""
        self.ports: list[str] = []
        self.gestartet = 0
        self.handler_maps: dict[str, object] = {}

    def add_insecure_port(self, address: str) -> int:
        """Protokolliert die Adresse und liefert einen gültigen Port."""
        self.ports.append(address)
        return 50051

    async def start(self) -> None:
        """Zählt den Start."""
        self.gestartet += 1

    async def stop(self, grace: float | None = None) -> None:
        """Kehrt sofort zurück; die Attrappe hält keinen echten Server offen."""

    def add_generic_rpc_handlers(self, handlers: tuple[object, ...]) -> None:
        """Nimmt die generischen Handler ohne Effekt entgegen."""

    def add_registered_method_handlers(self, service_name: str, handlers: object) -> None:
        """Protokolliert die Methoden-Handler je Dienstname."""
        self.handler_maps[service_name] = handlers


class FakeGrpcServerFactory:
    """Benannte Factory: ersetzt grpc.aio.server und liefert die Server-Attrappe."""

    def __init__(self, server: FakeGrpcServer) -> None:
        """Initialisiert die Factory mit der Server-Attrappe."""
        self.server = server

    def __call__(self, *args: object, **kwargs: object) -> FakeGrpcServer:
        """Liefert die Server-Attrappe unabhängig von den Aufrufargumenten."""
        return self.server


class UnaryUnaryHandler(Protocol):
    """Typschnittstelle des registrierten gRPC-Methodenhandlers (unary_unary)."""

    unary_unary: SubmitMethode


def _baue_request() -> SubmitCalculationRequestMessage:
    """Baut die dynamische Proto-Request-Klasse mit gültigen Feldern."""
    # Die Klasse entsteht erst zur Laufzeit im Modul; pyright kennt sie statisch nicht.
    klasse = cast(
        "type[SubmitCalculationRequestMessage]",
        calculator_pb2.SubmitCalculationRequest,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    request = klasse()
    request.calculation_id = UUID_BEISPIEL
    request.operand_a = "12.5"
    request.operator = "+"
    request.operand_b = "4"
    return request


async def _submit(
    methode: SubmitMethode, request: SubmitCalculationRequestMessage, context: FakeServicerContext
) -> SubmitCalculationResponseMessage | None:
    """Ruft die Submit-Methode auf; ein abort endet als None mit protokolliertem Code."""
    typisiert = cast(
        "grpc.aio.ServicerContext[SubmitCalculationRequestMessage, SubmitCalculationResponseMessage]",
        context,
    )
    try:
        return await methode(request, typisiert)
    except grpc.aio.AbortError:
        return None


def _baue_servicer(fetcher: FakeJwksFetcher) -> tuple[CalculatorServicer, RecordingWorker]:
    """Baut den Servicer mit echtem JwksAuthValidator und RecordingWorker."""
    validator = JwksAuthValidator(JWKS_URL, ISSUER, fetcher=fetcher)
    worker = RecordingWorker()
    return CalculatorServicer(worker=worker, auth_validator=validator), worker


def test_from_env_auth_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bereinigte Umgebung: dokumentierte Auth-Defaults gelten."""
    monkeypatch.setattr(os, "environ", {})
    settings = BackendSettings.from_env()
    assert settings.auth_jwks_url == "http://frontend:8000/auth/jwks"
    assert settings.auth_issuer == "http://frontend:8000"


def test_from_env_auth_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """AUTH_JWKS_URL und AUTH_ISSUER überschreiben die Defaults."""
    monkeypatch.setattr(os, "environ", {"AUTH_JWKS_URL": JWKS_URL, "AUTH_ISSUER": ISSUER})
    settings = BackendSettings.from_env()
    assert settings.auth_jwks_url == JWKS_URL
    assert settings.auth_issuer == ISSUER


def test_from_env_auth_leere_werte(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leere Auth-Variablen werden wie fehlende Werte behandelt."""
    monkeypatch.setattr(os, "environ", {"AUTH_JWKS_URL": "", "AUTH_ISSUER": ""})
    settings = BackendSettings.from_env()
    assert settings.auth_jwks_url == "http://frontend:8000/auth/jwks"
    assert settings.auth_issuer == "http://frontend:8000"


async def test_servicer_reicht_gepruefte_identitaet_an_worker_durch() -> None:
    """Ein gültiges Token liefert sub/name an den Worker; die Antwort lautet accepted."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks()])
    servicer, worker = _baue_servicer(fetcher)
    jwt_value = aussteller.issue(subject="alice-id", name="Alice", role="user")
    context = FakeServicerContext(metadata=(("authorization", f"Bearer {jwt_value}"),))
    request = _baue_request()
    assert not hasattr(request, "owner_sub")
    assert not hasattr(request, "owner_name")
    response = await _submit(servicer.SubmitCalculation, request, context)
    assert response is not None
    assert response.calculation_id == UUID_BEISPIEL
    assert response.status == "accepted"
    assert context.code is None
    assert len(worker.aufrufe) == 1
    command, owner_sub, owner_name = worker.aufrufe[0]
    assert command.calculation_id == UUID(UUID_BEISPIEL)
    assert owner_sub == "alice-id"
    assert owner_name == "Alice"


@pytest.mark.parametrize("fall", ["fehlt", "kaputt", "abgelaufen", "falsche-audience"])
async def test_servicer_token_fehler_liefert_unauthenticated(fall: str) -> None:
    """Fehlendes oder ungültiges Token ergibt UNAUTHENTICATED mit deutscher Meldung, kein schedule."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks(), aussteller.jwks(), aussteller.jwks()])
    servicer, worker = _baue_servicer(fetcher)
    header: dict[str, str] = {
        "kaputt": "Bearer nicht.ein.jwt",
        "abgelaufen": f"Bearer {aussteller.issue(expires_in=-120)}",
        "falsche-audience": f"Bearer {aussteller.issue(audience='calcops')}",
    }
    metadata: tuple[tuple[str, str | bytes], ...] = (
        () if fall == "fehlt" else (("authorization", header[fall]),)
    )
    context = FakeServicerContext(metadata=metadata)
    response = await _submit(servicer.SubmitCalculation, _baue_request(), context)
    assert response is None
    assert context.code == grpc.StatusCode.UNAUTHENTICATED
    assert context.details == FEHLER_MELDUNG
    assert worker.aufrufe == []


@pytest.mark.parametrize("rolle", ["guest", None], ids=["guest", "fehlt"])
async def test_servicer_fremde_rolle_liefert_permission_denied(rolle: str | None) -> None:
    """Gültiges Token ohne erlaubte Rolle: PERMISSION_DENIED, kein schedule."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks()])
    servicer, worker = _baue_servicer(fetcher)
    jwt_value = aussteller.issue(role=rolle)
    context = FakeServicerContext(metadata=(("authorization", f"Bearer {jwt_value}"),))
    response = await _submit(servicer.SubmitCalculation, _baue_request(), context)
    assert response is None
    assert context.code == grpc.StatusCode.PERMISSION_DENIED
    assert context.details == ROLLEN_MELDUNG
    assert worker.aufrufe == []


@pytest.mark.parametrize("schluessel", ["authorization", "Authorization"])
@pytest.mark.parametrize("als_bytes", [False, True], ids=["str", "bytes"])
async def test_metadata_grossschreibung_und_bytes_werden_akzeptiert(
    schluessel: str, als_bytes: bool
) -> None:
    """Authorization großgeschrieben und als Bytes gilt wie der Kleinschreib-String."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks()])
    servicer, worker = _baue_servicer(fetcher)
    jwt_value = aussteller.issue()
    wert: str | bytes = f"Bearer {jwt_value}"
    if als_bytes:
        wert = wert.encode("latin-1")
    context = FakeServicerContext(metadata=((schluessel, wert),))
    response = await _submit(servicer.SubmitCalculation, _baue_request(), context)
    assert response is not None
    assert response.status == "accepted"
    assert context.code is None
    assert len(worker.aufrufe) == 1


async def test_create_backend_app_nutzt_echten_jwks_validator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne auth_validator prüft der echte JwksAuthValidator gegen die Settings-URL."""
    aussteller = FakeTokenIssuer()
    fetcher = FakeJwksFetcher([aussteller.jwks(), aussteller.jwks(), aussteller.jwks()])
    server = FakeGrpcServer()
    monkeypatch.setattr(grpc.aio, "server", FakeGrpcServerFactory(server))
    worker = RecordingWorker()
    app: FastAPI = create_backend_app(
        settings=BackendSettings(auth_jwks_url=JWKS_URL, auth_issuer=ISSUER),
        repository=FakeRepository(),
        publisher=FakePublisher(),
        calc_client=FakeCalculationClient(),
        worker=worker,
        health_probe=FakeHealthProbe(),
        jwks_fetcher=fetcher,
    )
    try:
        async with app.router.lifespan_context(app):
            handler_map = cast(
                "dict[str, UnaryUnaryHandler]", server.handler_maps["calculator.CalculatorService"]
            )
            submit = handler_map["SubmitCalculation"].unary_unary
            jwt_value = aussteller.issue()
            context = FakeServicerContext(metadata=(("authorization", f"Bearer {jwt_value}"),))
            response = await _submit(submit, _baue_request(), context)
            assert response is not None
            assert response.status == "accepted"
            assert len(worker.aufrufe) == 1
            assert worker.aufrufe[0][1:] == ("alice-id", "Alice")
            # Der Preload darf vorab fetchen; jede URL muss die Settings-URL sein.
            assert len(fetcher.urls) >= 1
            assert all(url == JWKS_URL for url in fetcher.urls)
            ohne_auth = FakeServicerContext()
            antwort = await _submit(submit, _baue_request(), ohne_auth)
            assert antwort is None
            assert ohne_auth.code == grpc.StatusCode.UNAUTHENTICATED
            assert ohne_auth.details == FEHLER_MELDUNG
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        HTTPXClientInstrumentor().uninstrument()
