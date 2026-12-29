#!/usr/bin/env python3
# Linting: ruff check services/frontend/grpc_client.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, grpcio

"""gRPC-Client des Frontend-BFF zum Backend-``CalculatorService``.

Das Modul kapselt den ``SubmitCalculation``-Aufruf gegen den Backend-gRPC-Server
sowie die Abbildung der gRPC-Fehler auf die Browser-Fehler des Frontends. Die
Fehlerklassen sind die stabile Schnittstelle für die Fehlerabbildung in der
Berechnungs-API.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable, Sequence
from datetime import timedelta
from typing import Final, Protocol, cast

import grpc
from google.rpc import error_details_pb2, status_pb2  # pyright: ignore[reportMissingTypeStubs]
from grpc.aio import insecure_channel

from services.shared.proto import calculator_pb2

_RETRY_AFTER_FALLBACK: Final[int] = 5
_ID_MISMATCH_DETAIL: Final[str] = "Die Antwort-calculation_id weicht von der Anfrage ab."
_SUBMIT_METHOD: Final[str] = "/calculator.CalculatorService/SubmitCalculation"


class BackendGrpcValidationError(Exception):
    """gRPC-Status ``INVALID_ARGUMENT``: ungültige Eingabe → ``HTTP 422``.

    Die Detailmeldung stammt aus dem Backend (z. B. ungültiger Operand oder
    Division durch null).
    """


class BackendGrpcProtocolError(Exception):
    """Protokoll-, Transport- oder ID-Fehler des gRPC-Aufrufs → ``HTTP 502``.

    Umfasst ``INTERNAL``, Transportfehler, unerwartete Antwortformate sowie eine
    von der Anfrage abweichende ``calculation_id`` in der Antwort.
    """


class BackendGrpcUnavailableError(Exception):
    """gRPC-Status ``UNAVAILABLE`` (z. B. Überlast) → ``HTTP 503`` mit ``Retry-After``.

    Attributes:
        retry_after_seconds: Die aus der ``RetryInfo`` des Backends abgeleitete
            Wartezeit (aufgerundet, mindestens ``1`` s).
    """

    def __init__(self, retry_after_seconds: int) -> None:
        """Initialisiert den Fehler mit der Wartezeit.

        Args:
            retry_after_seconds: Die aufgerundete Wartezeit in Sekunden.
        """
        super().__init__(f"Backend nicht erreichbar; Retry-After {retry_after_seconds} s.")
        self.retry_after_seconds = retry_after_seconds


class BackendGrpcTimeoutError(BackendGrpcUnavailableError):
    """gRPC-Status ``DEADLINE_EXCEEDED`` → ``HTTP 503`` mit ``Retry-After``."""


class BackendGrpcClientProtocol(Protocol):
    """Vertrag für den gRPC-Aufruf ``CalculatorService.SubmitCalculation``."""

    async def submit(
        self,
        *,
        calculation_id: str,
        operand_a: str,
        operator: str,
        operand_b: str,
        authorization: str,
    ) -> None:
        """Übergibt einen Berechnungsauftrag an das Backend.

        Args:
            calculation_id: Die vom Frontend vergebene UUID des Auftrags.
            operand_a: Erster Operand als String.
            operator: Der Operator als String (``+``, ``-``, ``*`` oder ``/``).
            operand_b: Zweiter Operand als String.
            authorization: Der ``authorization``-Wert (``Bearer <token>``) mit
                Audience ``backend``.

        Raises:
            BackendGrpcValidationError: Bei ``INVALID_ARGUMENT``.
            BackendGrpcUnavailableError: Bei ``UNAVAILABLE``.
            BackendGrpcTimeoutError: Bei ``DEADLINE_EXCEEDED``.
            BackendGrpcProtocolError: Bei ``INTERNAL``, Transport- oder
                Protokollfehlern.
        """
        ...


class _SubmitRequest(Protocol):
    """Typschnittstelle der dynamischen ``SubmitCalculationRequest``-Klasse."""

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str


class _SubmitResponse(Protocol):
    """Typschnittstelle der dynamischen ``SubmitCalculationResponse``-Klasse."""

    calculation_id: str
    status: str


class _UnaryCall(Protocol):
    """Typschnittstelle eines unary-unary-Aufrufs über den Kanal."""

    def __call__(
        self,
        request: _SubmitRequest,
        *,
        timeout: float | None = None,
        metadata: Sequence[tuple[str, str | bytes]] | None = None,
    ) -> Awaitable[_SubmitResponse]:
        """Ruft den RPC mit Request, Timeout und Metadata ab."""
        ...


class _GrpcChannel(Protocol):
    """Typschnittstelle des ``grpc.aio``-Kanals für ``unary_unary``."""

    def unary_unary(
        self,
        method: str,
        request_serializer: Callable[[object], bytes] | None = None,
        response_deserializer: Callable[[bytes], object] | None = None,
    ) -> _UnaryCall:
        """Baut einen unary-unary-Aufruf für ``method``."""
        ...

    async def close(self) -> None:
        """Schließt den Kanal."""
        ...


class _StatusDetail(Protocol):
    """Typschnittstelle eines ``google.protobuf.Any``-Details."""

    def Is(self, descriptor: object) -> bool:  # noqa: N802 - Proto-API-Name ist Vertrag
        """Prüft, ob das Detail den Typ ``descriptor`` trägt."""
        ...

    def Unpack(self, message: object) -> None:  # noqa: N802 - Proto-API-Name ist Vertrag
        """Packt das Detail in ``message`` aus."""
        ...


class _StatusMessage(Protocol):
    """Typschnittstelle von ``google.rpc.Status`` für das Parsen der RetryInfo."""

    details: Sequence[_StatusDetail]

    def ParseFromString(self, data: bytes) -> None:  # noqa: N802 - Proto-API-Name ist Vertrag
        """Parst die serialisierten Status-Bytes."""
        ...


class _RetryDelay(Protocol):
    """Typschnittstelle der ``RetryInfo.retry_delay``-Dauer."""

    def ToTimedelta(self) -> timedelta:  # noqa: N802 - Proto-API-Name ist Vertrag
        """Wandelt die Dauer in ``timedelta`` um."""
        ...


class _RetryInfo(Protocol):
    """Typschnittstelle von ``google.rpc.RetryInfo``."""

    retry_delay: _RetryDelay


def _map_grpc_error(error: grpc.aio.AioRpcError) -> Exception:
    """Bildet einen ``AioRpcError`` auf die Frontend-Fehlerklassen ab.

    Args:
        error: Der aufgetretene gRPC-Fehler.

    Returns:
        Die passende Fehlerinstanz für die Browser-Fehlerabbildung.
    """
    code = error.code()
    if code == grpc.StatusCode.INVALID_ARGUMENT:
        return BackendGrpcValidationError(error.details())
    if code == grpc.StatusCode.UNAVAILABLE:
        return BackendGrpcUnavailableError(_retry_after_seconds(error))
    if code == grpc.StatusCode.DEADLINE_EXCEEDED:
        return BackendGrpcTimeoutError(_retry_after_seconds(error))
    return BackendGrpcProtocolError(error.details())


def _retry_after_seconds(error: grpc.aio.AioRpcError) -> int:
    """Liest die RetryInfo aus ``grpc-status-details-bin`` (Fallback ``5``).

    Args:
        error: Der gRPC-Fehler mit optionalem Trailing-Metadata.

    Returns:
        Die aufgerundete Wartezeit (mindestens ``1`` s) oder ``5``.
    """
    metadata = error.trailing_metadata()
    if metadata is None:
        return _RETRY_AFTER_FALLBACK
    for key, value in metadata:
        if key == "grpc-status-details-bin":
            retry = _retry_aus_status(value)
            if retry is not None:
                return retry
    return _RETRY_AFTER_FALLBACK


def _retry_aus_status(raw: str | bytes) -> int | None:
    """Extrahiert die RetryInfo-Dauer aus einem serialisierten Status.

    Args:
        raw: Die serialisierten ``google.rpc.Status``-Bytes.

    Returns:
        Die aufgerundete Dauer (mindestens ``1`` s) oder ``None`` ohne RetryInfo.
    """
    daten = raw.encode("latin-1") if isinstance(raw, str) else raw
    try:
        status = cast("_StatusMessage", status_pb2.Status())
        status.ParseFromString(daten)
        for detail in status.details:
            if not detail.Is(error_details_pb2.RetryInfo.DESCRIPTOR):
                continue
            retry_info = cast("_RetryInfo", error_details_pb2.RetryInfo())
            detail.Unpack(retry_info)
            sekunden = retry_info.retry_delay.ToTimedelta().total_seconds()
            return max(1, math.ceil(sekunden))
    except Exception:
        return None
    return None


class BackendGrpcClient:
    """Produktiver gRPC-Client zum Backend-``CalculatorService``."""

    def __init__(self, target: str, timeout_seconds: float) -> None:
        """Initialisiert den Client mit Zieladresse und Zeitlimit.

        Args:
            target: Das gRPC-Ziel im Format ``host:port``.
            timeout_seconds: Das Zeitlimit des Aufrufs in Sekunden.
        """
        self._target = target
        self._timeout_seconds = timeout_seconds

    async def submit(
        self,
        *,
        calculation_id: str,
        operand_a: str,
        operator: str,
        operand_b: str,
        authorization: str,
    ) -> None:
        """Übergibt einen Berechnungsauftrag an das Backend.

        Args:
            calculation_id: Die vom Frontend vergebene UUID des Auftrags.
            operand_a: Erster Operand als String.
            operator: Der Operator als String.
            operand_b: Zweiter Operand als String.
            authorization: Der ``authorization``-Wert (``Bearer <token>``).

        Raises:
            BackendGrpcValidationError: Bei ``INVALID_ARGUMENT``.
            BackendGrpcUnavailableError: Bei ``UNAVAILABLE``.
            BackendGrpcTimeoutError: Bei ``DEADLINE_EXCEEDED``.
            BackendGrpcProtocolError: Bei ``INTERNAL``, Transport- oder
                Protokollfehlern sowie abweichender Antwort-ID.
        """
        request = _baue_request(calculation_id, operand_a, operator, operand_b)
        channel = cast("_GrpcChannel", insecure_channel(self._target))
        try:
            call = channel.unary_unary(
                _SUBMIT_METHOD,
                request_serializer=_request_serializer(),
                response_deserializer=_response_deserializer(),
            )
            response = await call(
                request,
                timeout=self._timeout_seconds,
                metadata=(("authorization", authorization),),
            )
        except grpc.aio.AioRpcError as error:
            raise _map_grpc_error(error) from error
        except Exception as error:
            raise BackendGrpcProtocolError(str(error)) from error
        finally:
            await channel.close()
        if response.calculation_id != calculation_id:
            raise BackendGrpcProtocolError(_ID_MISMATCH_DETAIL)


def _request_serializer() -> Callable[[object], bytes]:
    """Liefert die Proto-Serialisierungsfunktion des Requests.

    Returns:
        Die ``SubmitCalculationRequest.SerializeToString``-Methode.
    """
    return cast(
        "Callable[[object], bytes]",
        calculator_pb2.SubmitCalculationRequest.SerializeToString,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )


def _response_deserializer() -> Callable[[bytes], object]:
    """Liefert die Proto-Deserialisierungsfunktion der Antwort.

    Returns:
        Die ``SubmitCalculationResponse.FromString``-Methode.
    """
    return cast(
        "Callable[[bytes], object]",
        calculator_pb2.SubmitCalculationResponse.FromString,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )


def _baue_request(
    calculation_id: str, operand_a: str, operator: str, operand_b: str
) -> _SubmitRequest:
    """Baut die dynamische ``SubmitCalculationRequest``-Nachricht.

    Args:
        calculation_id: Die UUID des Auftrags.
        operand_a: Erster Operand.
        operator: Der Operator.
        operand_b: Zweiter Operand.

    Returns:
        Die befüllte Proto-Request-Nachricht.
    """
    klasse = cast(
        "type[_SubmitRequest]",
        calculator_pb2.SubmitCalculationRequest,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    request = klasse()
    request.calculation_id = calculation_id
    request.operand_a = operand_a
    request.operator = operator
    request.operand_b = operand_b
    return request
