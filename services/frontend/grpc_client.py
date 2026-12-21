#!/usr/bin/env python3
# Linting: ruff check services/frontend/grpc_client.py
# Testing: pytest tests/unit/test_frontend_grpc_client.py
# Frameworks: ruff, pytest
"""Asynchroner gRPC-Client vom Frontend zum Backend."""

from collections.abc import Awaitable
from typing import Protocol, cast, runtime_checkable

import grpc
from google.protobuf.message import DecodeError
from google.rpc import status_pb2  # pyright: ignore[reportMissingTypeStubs]
from google.rpc.error_details_pb2 import RetryInfo  # pyright: ignore[reportMissingTypeStubs]

from services.shared.models import SubmitCalculationCommand
from services.shared.proto import calculator_pb2
from services.shared.proto.calculator_pb2_grpc import CalculatorServiceStub

_STATUS_DETAILS_KEY = "grpc-status-details-bin"
_RETRY_INFO_TYPE_URL = "type.googleapis.com/google.rpc.RetryInfo"


class _CalculatorServiceStub(Protocol):
    """Typisierter Ausschnitt des generierten gRPC-Stubs."""

    def SubmitCalculation(  # noqa: N802 - Name des generierten RPCs
        self,
        request: calculator_pb2.SubmitCalculationRequest,
        *,
        metadata: tuple[tuple[str, str], ...] | None = None,
        timeout: float | None = None,
    ) -> Awaitable[calculator_pb2.SubmitCalculationResponse]:
        """Startet den unären RPC und liefert die Antwort beim Await."""
        ...


class GrpcClientError(RuntimeError):
    """Das Backend hat den Auftrag als ungültig abgelehnt (``INVALID_ARGUMENT``)."""


class GrpcUnavailableError(RuntimeError):
    """Das Backend ist überlastet oder hat die Frist überschritten."""

    def __init__(self, message: str, retry_after: int | None = None) -> None:
        """Speichert Meldung und optionalen ``Retry-After``-Sekundenwert."""
        super().__init__(message)
        self.retry_after = retry_after


class GrpcAuthError(RuntimeError):
    """Das Backend hat Token oder Rolle abgelehnt."""


class GrpcInternalError(RuntimeError):
    """Das Backend hat einen unerwarteten Serverfehler gemeldet."""


class GrpcTransportError(RuntimeError):
    """Der gRPC-Transport zum Backend ist fehlgeschlagen."""


class GrpcProtocolError(RuntimeError):
    """Die gRPC-Antwort ist strukturell unerwartet."""


def _retry_after_seconds(error: grpc.aio.AioRpcError) -> int | None:
    """Liest ``RetryInfo`` aus den Status-Details eines gRPC-Fehlers.

    Args:
        error: Fehler des beendeten RPC-Aufrufs.

    Returns:
        Positive Wartezeit in Sekunden oder ``None`` ohne verwertbares Detail.
    """
    metadata = dict(error.trailing_metadata() or ())
    raw = metadata.get(_STATUS_DETAILS_KEY)
    if not isinstance(raw, bytes):
        return None
    try:
        status = status_pb2.Status.FromString(raw)
    except DecodeError:
        return None
    for detail in status.details:
        if detail.type_url != _RETRY_INFO_TYPE_URL:
            continue
        info = RetryInfo()
        if not detail.Unpack(info):
            continue
        seconds = info.retry_delay.seconds + (1 if info.retry_delay.nanos > 0 else 0)
        return seconds if seconds >= 1 else None
    return None


def _map_rpc_error(error: grpc.aio.AioRpcError) -> Exception:
    """Übersetzt einen gRPC-Statuscode in die passende Client-Fehlerklasse.

    Args:
        error: Fehler des beendeten RPC-Aufrufs.

    Returns:
        Die zum Statuscode passende Ausnahme.
    """
    code = error.code()
    details = error.details() or "ohne Details"
    if code == grpc.StatusCode.INVALID_ARGUMENT:
        return GrpcClientError(f"Das Backend hat den Auftrag abgelehnt: {details}")
    if code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
        return GrpcUnavailableError(
            f"Das Backend ist nicht erreichbar oder überlastet: {details}",
            retry_after=_retry_after_seconds(error),
        )
    if code in (grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.PERMISSION_DENIED):
        return GrpcAuthError(f"Das Backend hat Token oder Rolle abgelehnt: {details}")
    if code == grpc.StatusCode.INTERNAL:
        return GrpcInternalError(f"Das Backend hat einen Serverfehler gemeldet: {details}")
    return GrpcTransportError(
        f"Der gRPC-Aufruf an das Backend ist fehlgeschlagen ({code.name}): {details}"
    )


@runtime_checkable
class BackendGrpcClientProtocol(Protocol):
    """Schnittstelle für den ``SubmitCalculation``-gRPC-Aufruf."""

    async def submit_calculation(
        self,
        cmd: SubmitCalculationCommand,
        bearer_token: str,
    ) -> str:
        """Übermittelt einen Berechnungsauftrag und liefert die akzeptierte ID."""
        ...


class BackendGrpcClient:
    """Ruft ``calculator.CalculatorService/SubmitCalculation`` über gRPC auf."""

    def __init__(self, channel: grpc.aio.Channel, timeout: float | None = None) -> None:
        """Speichert den gRPC-Kanal und die optionale Frist.

        Args:
            channel: Asynchroner gRPC-Kanal zum Backend.
            timeout: Frist für den RPC-Aufruf in Sekunden; ``None`` ohne Frist.
        """
        self._channel = channel
        self._timeout = timeout
        self._stub = cast(_CalculatorServiceStub, CalculatorServiceStub(channel))

    @property
    def channel(self) -> grpc.aio.Channel:
        """Liefert den verwendeten gRPC-Kanal."""
        return self._channel

    async def submit_calculation(
        self,
        cmd: SubmitCalculationCommand,
        bearer_token: str,
    ) -> str:
        """Übermittelt einen Auftrag samt Bearer-Token und liefert die angenommene ID.

        Args:
            cmd: Bereits validierter Berechnungsauftrag.
            bearer_token: Kurzlebiges, vom Frontend ausgestelltes RS256-Token.

        Returns:
            Die vom Backend bestätigte ``calculation_id``.

        Raises:
            GrpcClientError: Wenn das Backend die Eingabe ablehnt.
            GrpcUnavailableError: Wenn das Backend überlastet oder nicht
                erreichbar ist.
            GrpcAuthError: Wenn Token oder Rolle abgelehnt werden.
            GrpcInternalError: Wenn das Backend einen Serverfehler meldet.
            GrpcTransportError: Wenn der Aufruf aus einem anderen Grund scheitert.
            GrpcProtocolError: Wenn die Antwort nicht zur gesendeten ID passt.
        """
        request = calculator_pb2.SubmitCalculationRequest(
            calculation_id=str(cmd.calculation_id),
            operand_a=str(cmd.operand_a),
            operator=cmd.operator,
            operand_b=str(cmd.operand_b),
        )
        metadata = (("authorization", f"Bearer {bearer_token}"),)
        try:
            response = await self._stub.SubmitCalculation(
                request,
                metadata=metadata,
                timeout=self._timeout,
            )
        except grpc.aio.AioRpcError as exc:
            raise _map_rpc_error(exc) from exc
        except grpc.RpcError as exc:
            raise GrpcTransportError(f"Der gRPC-Aufruf ist fehlgeschlagen: {exc}") from exc
        accepted_id = response.calculation_id
        if accepted_id != request.calculation_id:
            raise GrpcProtocolError(
                "Die gRPC-Antwort bestätigt eine andere calculation_id als gesendet."
            )
        return accepted_id
