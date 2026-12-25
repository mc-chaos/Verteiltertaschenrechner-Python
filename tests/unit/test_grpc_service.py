#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_soap_protocol.py
# Testing: pytest tests/unit/test_grpc_service.py
# Frameworks: ruff, pytest, grpc
"""Unit-Tests für den gRPC-Servicer ``CalculatorService.SubmitCalculation``.

Der Servicer wird direkt mit einem Fake-``grpc.aio.ServicerContext`` aufgerufen.
Damit werden Statuscodes, Details und die ``RetryInfo``-Trailing-Metadata ohne
Netzwerk geprüft.
"""

import logging
from functools import cache
from typing import Any, cast

import grpc
import pytest
from fastapi import FastAPI
from google.rpc import error_details_pb2, status_pb2  # pyright: ignore[reportMissingTypeStubs]
from jwt.algorithms import RSAAlgorithm
from opentelemetry.sdk.metrics import MeterProvider

from services.backend.app import CalculatorServicer
from services.backend.worker import WorkerOverloadedError
from services.frontend.auth.tokens import TokenIssuer
from services.shared.bearer_auth import (
    BearerTokenValidator,
    InsufficientScopeError,
    InvalidTokenError,
    StaticKeyResolver,
    TokenIdentity,
)
from services.shared.models import SubmitCalculationCommand
from services.shared.proto import calculator_pb2
from tests.unit.support import FakeServicerContext

_CALCULATION_ID = "550e8400-e29b-41d4-a716-446655440000"
_ISSUER = "http://frontend:8000"


class RecordingWorker:
    """Worker-Ersatz, der Aufträge und Subjekt-Token festhält."""

    def __init__(self, error: Exception | None = None) -> None:
        """Speichert einen optionalen Schedule-Fehler."""
        self.error = error
        self.scheduled: list[tuple[SubmitCalculationCommand, str | None]] = []

    def schedule(
        self,
        cmd: SubmitCalculationCommand,
        subject_token: str | None = None,
    ) -> None:
        """Zeichnet den Auftrag auf oder löst den konfigurierten Fehler aus."""
        if self.error is not None:
            raise self.error
        self.scheduled.append((cmd, subject_token))


class RaisingValidator:
    """Validator-Ersatz, der einen festen Fehler auslöst."""

    def __init__(self, error: Exception) -> None:
        """Speichert den Fehler."""
        self.error = error
        self.calls: list[tuple[str | None, str]] = []

    async def validate(
        self,
        authorization: str | None,
        *,
        audience: str,
        required_scope: str | None = None,
    ) -> TokenIdentity:
        """Zeichnet die Argumente auf und löst den Fehler aus."""
        del required_scope
        self.calls.append((authorization, audience))
        raise self.error


@cache
def _auth() -> tuple[TokenIssuer, BearerTokenValidator]:
    """Erzeugt einmalig einen Test-Aussteller und den passenden Validator."""
    issuer = TokenIssuer(issuer=_ISSUER, ttl_seconds=60)
    keys = cast(list[dict[str, Any]], issuer.jwks()["keys"])
    public_key = RSAAlgorithm.from_jwk(keys[0])
    resolver = StaticKeyResolver({issuer.kid: public_key})
    return issuer, BearerTokenValidator(resolver, issuer=_ISSUER)


def _token(
    *,
    subject: str = "7",
    name: str = "ada",
    role: str = "user",
    audience: str = "backend",
) -> str:
    """Stellt ein gültiges Test-Token aus."""
    issuer, _ = _auth()
    return issuer.issue(
        subject=subject,
        name=name,
        role=role,
        audience=audience,
    )


def _servicer(
    worker: RecordingWorker | None = None,
    validator: Any = None,
) -> CalculatorServicer:
    """Baut den Servicer mit Fake-App-State und optionalem Validator."""
    _, default_validator = _auth()
    app = FastAPI()
    app.state.worker = worker
    counter = MeterProvider().get_meter("test").create_counter("test")
    return CalculatorServicer(
        app,
        validator if validator is not None else default_validator,
        logging.getLogger("test"),
        counter,
    )


def _request(
    *,
    calculation_id: str = _CALCULATION_ID,
    operand_a: str = "5",
    operator: str = "+",
    operand_b: str = "3",
) -> calculator_pb2.SubmitCalculationRequest:
    """Baut einen gRPC-Request mit wählbaren Feldern."""
    return calculator_pb2.SubmitCalculationRequest(
        calculation_id=calculation_id,
        operand_a=operand_a,
        operator=operator,
        operand_b=operand_b,
    )


def _context(token: str | None = None) -> FakeServicerContext:
    """Baut einen Kontext mit optionalem Bearer-Token."""
    metadata = (("authorization", f"Bearer {token}"),) if token is not None else ()
    return FakeServicerContext(metadata)


def _retry_info_seconds(context: FakeServicerContext) -> int | None:
    """Liest die ``RetryInfo``-Sekunden aus der Trailing-Metadata."""
    metadata = dict(context.sent_trailing_metadata or ())
    raw = metadata.get("grpc-status-details-bin")
    if raw is None:
        return None
    status = status_pb2.Status.FromString(raw)
    for detail in status.details:
        info = error_details_pb2.RetryInfo()
        if detail.Unpack(info):
            return info.retry_delay.seconds
    return None


async def test_valid_request_returns_accepted_and_calculation_id() -> None:
    """Ein gültiger Auftrag wird bestätigt und an den Worker übergeben."""
    worker = RecordingWorker()
    servicer = _servicer(worker)
    context = _context(_token())

    response = await servicer.SubmitCalculation(_request(), context)  # type: ignore[arg-type]

    assert response.status == "accepted"
    assert response.calculation_id == _CALCULATION_ID
    assert context.status_code is None
    assert len(worker.scheduled) == 1


async def test_invalid_uuid_returns_invalid_argument() -> None:
    """Eine ungültige ``calculation_id`` ergibt ``INVALID_ARGUMENT``."""
    worker = RecordingWorker()
    context = _context(_token())

    response = await _servicer(worker).SubmitCalculation(  # type: ignore[arg-type]
        _request(calculation_id="keine-uuid"), context
    )

    assert context.status_code == grpc.StatusCode.INVALID_ARGUMENT
    assert response.calculation_id == ""
    assert worker.scheduled == []


async def test_unknown_operator_returns_invalid_argument() -> None:
    """Ein unbekannter Operator ergibt ``INVALID_ARGUMENT``."""
    context = _context(_token())

    await _servicer(RecordingWorker()).SubmitCalculation(  # type: ignore[arg-type]
        _request(operator="%"), context
    )

    assert context.status_code == grpc.StatusCode.INVALID_ARGUMENT


async def test_too_many_fractional_digits_returns_invalid_argument() -> None:
    """Mehr als zehn Nachkommastellen ergeben ``INVALID_ARGUMENT``."""
    context = _context(_token())

    await _servicer(RecordingWorker()).SubmitCalculation(  # type: ignore[arg-type]
        _request(operand_a="1.12345678901"), context
    )

    assert context.status_code == grpc.StatusCode.INVALID_ARGUMENT


async def test_operand_above_magnitude_limit_returns_invalid_argument() -> None:
    """Ein Betrag über 1e12 ergibt ``INVALID_ARGUMENT``."""
    context = _context(_token())

    await _servicer(RecordingWorker()).SubmitCalculation(  # type: ignore[arg-type]
        _request(operand_a="1e13"), context
    )

    assert context.status_code == grpc.StatusCode.INVALID_ARGUMENT


async def test_division_by_zero_returns_invalid_argument_without_scheduling() -> None:
    """Division durch Null ergibt ``INVALID_ARGUMENT`` und keinen Worker-Auftrag."""
    worker = RecordingWorker()
    context = _context(_token())

    await _servicer(worker).SubmitCalculation(  # type: ignore[arg-type]
        _request(operator="/", operand_b="0"), context
    )

    assert context.status_code == grpc.StatusCode.INVALID_ARGUMENT
    assert context.status_details is not None
    assert "Null" in context.status_details
    assert worker.scheduled == []


async def test_missing_token_returns_unauthenticated() -> None:
    """Ohne Authorization-Metadata ergibt ``UNAUTHENTICATED``."""
    worker = RecordingWorker()
    context = _context()

    await _servicer(worker).SubmitCalculation(_request(), context)  # type: ignore[arg-type]

    assert context.status_code == grpc.StatusCode.UNAUTHENTICATED
    assert worker.scheduled == []


async def test_invalid_token_returns_unauthenticated() -> None:
    """Ein unparsebares Token ergibt ``UNAUTHENTICATED``."""
    context = _context("kein-gueltiges-token")

    await _servicer(RecordingWorker()).SubmitCalculation(  # type: ignore[arg-type]
        _request(), context
    )

    assert context.status_code == grpc.StatusCode.UNAUTHENTICATED


async def test_wrong_audience_returns_unauthenticated() -> None:
    """Ein Token für einen anderen Empfänger ergibt ``UNAUTHENTICATED``."""
    context = _context(_token(audience="calcops"))

    await _servicer(RecordingWorker()).SubmitCalculation(  # type: ignore[arg-type]
        _request(), context
    )

    assert context.status_code == grpc.StatusCode.UNAUTHENTICATED


async def test_guest_role_returns_permission_denied() -> None:
    """Eine gültige Identität ohne erlaubte Rolle ergibt ``PERMISSION_DENIED``."""
    worker = RecordingWorker()
    context = _context(_token(role="guest"))

    await _servicer(worker).SubmitCalculation(_request(), context)  # type: ignore[arg-type]

    assert context.status_code == grpc.StatusCode.PERMISSION_DENIED
    assert worker.scheduled == []


async def test_insufficient_scope_returns_permission_denied() -> None:
    """Ein ``InsufficientScopeError`` des Validators ergibt ``PERMISSION_DENIED``."""
    validator = RaisingValidator(InsufficientScopeError("Scope fehlt."))
    context = _context(_token())

    await _servicer(RecordingWorker(), validator).SubmitCalculation(  # type: ignore[arg-type]
        _request(), context
    )

    assert context.status_code == grpc.StatusCode.PERMISSION_DENIED
    assert validator.calls[0][1] == "backend"


async def test_invalid_token_error_from_validator_returns_unauthenticated() -> None:
    """Ein ``InvalidTokenError`` des Validators ergibt ``UNAUTHENTICATED``."""
    validator = RaisingValidator(InvalidTokenError("Token abgelaufen"))
    context = _context(_token())

    await _servicer(RecordingWorker(), validator).SubmitCalculation(  # type: ignore[arg-type]
        _request(), context
    )

    assert context.status_code == grpc.StatusCode.UNAUTHENTICATED


async def test_missing_worker_returns_unavailable_with_retry_info() -> None:
    """Ohne initialisierten Worker antwortet der Servicer ``UNAVAILABLE`` mit RetryInfo."""
    context = _context(_token())

    await _servicer(None).SubmitCalculation(_request(), context)  # type: ignore[arg-type]

    assert context.status_code == grpc.StatusCode.UNAVAILABLE
    assert _retry_info_seconds(context) == 5


async def test_overloaded_worker_returns_unavailable_with_retry_info() -> None:
    """Eine volle Warteschlange ergibt ``UNAVAILABLE`` mit ``RetryInfo`` von 5 Sekunden."""
    worker = RecordingWorker(WorkerOverloadedError("ausgelastet"))
    context = _context(_token())

    await _servicer(worker).SubmitCalculation(_request(), context)  # type: ignore[arg-type]

    assert context.status_code == grpc.StatusCode.UNAVAILABLE
    assert _retry_info_seconds(context) == 5


@pytest.mark.parametrize("role", ["admin", "user"])
async def test_owner_identity_comes_from_token(role: str) -> None:
    """``sub``/``name`` des Tokens landen als Eigentümer im Worker-Auftrag."""
    worker = RecordingWorker()
    context = _context(_token(subject="42", name="Ada Lovelace", role=role))

    await _servicer(worker).SubmitCalculation(_request(), context)  # type: ignore[arg-type]

    command, _subject_token = worker.scheduled[0]
    assert command.owner_sub == "42"
    assert command.owner_name == "Ada Lovelace"


async def test_subject_token_is_forwarded_to_worker() -> None:
    """Das geprüfte Bearer-Token wird als Subjekt-Token an den Worker gegeben."""
    worker = RecordingWorker()
    token = _token()
    context = _context(token)

    await _servicer(worker).SubmitCalculation(_request(), context)  # type: ignore[arg-type]

    _command, subject_token = worker.scheduled[0]
    assert subject_token == token
