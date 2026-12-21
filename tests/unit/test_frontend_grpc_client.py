#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_soap_client.py
# Testing: pytest tests/unit/test_frontend_grpc_client.py
# Frameworks: ruff, pytest, grpc
"""Unit-Tests für :class:`BackendGrpcClient` im Frontend-Service.

Der generierte Stub läuft gegen einen echten in-process ``grpc.aio``-Server;
dadurch werden Statuscodes, Details und ``RetryInfo``-Trailing-Metadata wie im
echten gRPC-Transport ausgewertet.
"""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID, uuid4

import grpc
import pytest
from google.rpc import error_details_pb2, status_pb2  # pyright: ignore[reportMissingTypeStubs]

from services.frontend.grpc_client import (
    BackendGrpcClient,
    GrpcAuthError,
    GrpcClientError,
    GrpcInternalError,
    GrpcProtocolError,
    GrpcTransportError,
    GrpcUnavailableError,
)
from services.shared.models import SubmitCalculationCommand
from services.shared.proto import calculator_pb2, calculator_pb2_grpc

_BEARER_VALUE = "test-bearer-token"
_Context = grpc.aio.ServicerContext[
    calculator_pb2.SubmitCalculationRequest,
    calculator_pb2.SubmitCalculationResponse,
]
_Behavior = Callable[
    [calculator_pb2.SubmitCalculationRequest, _Context],
    Awaitable[calculator_pb2.SubmitCalculationResponse],
]


def _command() -> SubmitCalculationCommand:
    """Erzeugt einen gültigen Berechnungsauftrag."""
    return SubmitCalculationCommand(
        calculation_id=uuid4(),
        operand_a="12.5",
        operator="*",
        operand_b="4",
    )


class _ScriptedServicer(calculator_pb2_grpc.CalculatorServiceServicer):  # type: ignore[misc]
    """Servicer, der das konfigurierte Verhalten ausführt und Metadata festhält."""

    def __init__(self, behavior: _Behavior) -> None:
        """Speichert das Verhalten für den RPC."""
        self._behavior = behavior
        self.metadata: list[tuple[str, str | bytes]] = []

    async def SubmitCalculation(  # noqa: N802 - Name des generierten RPCs
        self,
        request: calculator_pb2.SubmitCalculationRequest,
        context: _Context,
    ) -> calculator_pb2.SubmitCalculationResponse:
        """Zeichnet die Metadata auf und delegiert an das Verhalten."""
        self.metadata = list(context.invocation_metadata() or ())
        return await self._behavior(request, context)


@asynccontextmanager
async def _running_client(
    behavior: _Behavior,
) -> AsyncGenerator[tuple[BackendGrpcClient, _ScriptedServicer]]:
    """Startet einen in-process gRPC-Server und verbindet einen Client damit."""
    server = grpc.aio.server()
    servicer = _ScriptedServicer(behavior)
    calculator_pb2_grpc.add_CalculatorServiceServicer_to_server(  # pyright: ignore[reportUnknownMemberType]
        servicer, server
    )
    port = server.add_insecure_port("localhost:0")
    await server.start()
    channel = grpc.aio.insecure_channel(f"localhost:{port}")
    try:
        yield BackendGrpcClient(channel), servicer
    finally:
        await channel.close()
        await server.stop(None)


async def _accept(
    request: calculator_pb2.SubmitCalculationRequest,
    context: _Context,
) -> calculator_pb2.SubmitCalculationResponse:
    """Bestätigt den Auftrag mit derselben ID."""
    del context
    return calculator_pb2.SubmitCalculationResponse(
        calculation_id=request.calculation_id,
        status="accepted",
    )


def _abort(
    code: grpc.StatusCode,
    details: str,
) -> _Behavior:
    """Erzeugt ein Verhalten, das den RPC mit einem Statuscode abbricht."""

    async def behavior(
        request: calculator_pb2.SubmitCalculationRequest,
        context: _Context,
    ) -> calculator_pb2.SubmitCalculationResponse:
        del request
        await context.abort(code, details)
        raise AssertionError("context.abort kehrt nicht zurück")

    return behavior


def _unavailable(with_retry_info: bool) -> _Behavior:
    """Erzeugt ein UNAVAILABLE-Verhalten mit optionaler ``RetryInfo``-Detail."""

    async def behavior(
        request: calculator_pb2.SubmitCalculationRequest,
        context: _Context,
    ) -> calculator_pb2.SubmitCalculationResponse:
        del request
        context.set_code(grpc.StatusCode.UNAVAILABLE)
        context.set_details("Backend überlastet.")
        if with_retry_info:
            status = status_pb2.Status(
                code=grpc.StatusCode.UNAVAILABLE.value[0],
                message="Backend überlastet.",
            )
            status.details.add().Pack(error_details_pb2.RetryInfo(retry_delay=timedelta(seconds=5)))
            context.set_trailing_metadata(
                (("grpc-status-details-bin", status.SerializeToString()),)
            )
        return calculator_pb2.SubmitCalculationResponse()

    return behavior


async def _mismatch(
    request: calculator_pb2.SubmitCalculationRequest,
    context: _Context,
) -> calculator_pb2.SubmitCalculationResponse:
    """Bestätigt eine andere als die gesendete ID."""
    del context
    return calculator_pb2.SubmitCalculationResponse(
        calculation_id=str(UUID(int=1)),
        status="accepted",
    )


async def test_grpc_client_sends_command_and_bearer_metadata() -> None:
    """Der Client sendet alle Felder und das Bearer-Token als Metadata."""
    command = _command()
    async with _running_client(_accept) as (grpc_client, servicer):
        accepted = await grpc_client.submit_calculation(command, _BEARER_VALUE)

    assert accepted == str(command.calculation_id)
    assert ("authorization", f"Bearer {_BEARER_VALUE}") in servicer.metadata


async def test_grpc_client_maps_invalid_argument_to_client_error() -> None:
    """``INVALID_ARGUMENT`` wird zu ``GrpcClientError``."""
    async with _running_client(_abort(grpc.StatusCode.INVALID_ARGUMENT, "UUID ungültig")) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcClientError, match="UUID ungültig"):
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)


async def test_grpc_client_maps_unauthenticated_to_auth_error() -> None:
    """``UNAUTHENTICATED`` wird zu ``GrpcAuthError``."""
    async with _running_client(_abort(grpc.StatusCode.UNAUTHENTICATED, "Token fehlt")) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcAuthError):
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)


async def test_grpc_client_maps_permission_denied_to_auth_error() -> None:
    """``PERMISSION_DENIED`` wird zu ``GrpcAuthError``."""
    async with _running_client(_abort(grpc.StatusCode.PERMISSION_DENIED, "Rolle fehlt")) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcAuthError):
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)


async def test_grpc_client_reads_retry_info_from_unavailable() -> None:
    """``UNAVAILABLE`` mit ``RetryInfo`` liefert ``retry_after`` in Sekunden."""
    async with _running_client(_unavailable(with_retry_info=True)) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcUnavailableError) as excinfo:
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)

    assert excinfo.value.retry_after == 5


async def test_grpc_client_unavailable_without_retry_info_has_no_delay() -> None:
    """Ohne ``RetryInfo`` bleibt ``retry_after`` ``None``."""
    async with _running_client(_unavailable(with_retry_info=False)) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcUnavailableError) as excinfo:
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)

    assert excinfo.value.retry_after is None


async def test_grpc_client_maps_deadline_exceeded_to_unavailable() -> None:
    """``DEADLINE_EXCEEDED`` gilt wie ``UNAVAILABLE`` als Überlast."""
    async with _running_client(_abort(grpc.StatusCode.DEADLINE_EXCEEDED, "Frist abgelaufen")) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcUnavailableError):
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)


async def test_grpc_client_maps_internal_to_internal_error() -> None:
    """``INTERNAL`` wird zu ``GrpcInternalError``."""
    async with _running_client(_abort(grpc.StatusCode.INTERNAL, "Serverfehler")) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcInternalError):
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)


async def test_grpc_client_maps_unknown_status_to_transport_error() -> None:
    """Andere Statuscodes werden als ``GrpcTransportError`` gemeldet."""
    async with _running_client(_abort(grpc.StatusCode.UNKNOWN, "unbekannt")) as (
        grpc_client,
        _servicer,
    ):
        with pytest.raises(GrpcTransportError):
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)


async def test_grpc_client_rejects_mismatched_response_id() -> None:
    """Eine Antwort mit anderer ``calculation_id`` ist ein Protokollfehler."""
    async with _running_client(_mismatch) as (grpc_client, _servicer):
        with pytest.raises(GrpcProtocolError):
            await grpc_client.submit_calculation(_command(), _BEARER_VALUE)
