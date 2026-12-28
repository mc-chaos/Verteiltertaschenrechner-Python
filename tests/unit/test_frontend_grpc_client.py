#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_grpc_client.py
# Testing: pytest tests/unit/test_frontend_grpc_client.py
# Frameworks: ruff, pytest, grpcio, protobuf

"""Unit-Tests für den gRPC-Client des Frontend-BFF (TASK-61).

Geprüft werden der Proto-Request (Felder, Metadata, Timeout), die ID-Korrelation
der Antwort und die Abbildung der gRPC-Status auf die Fehlerklassen inklusive
Retry-After aus ``grpc-status-details-bin`` (RetryInfo, aufgerundet, min 1 s,
Fallback 5 s). Der Kanal läuft über eine benannte Attrappe ohne Netzwerk.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from types import TracebackType
from typing import Final, Protocol, cast

import grpc
import pytest
from google.rpc import error_details_pb2, status_pb2  # pyright: ignore[reportMissingTypeStubs]

from services.frontend import grpc_client as grpc_client_modul
from services.frontend.grpc_client import (
    BackendGrpcClient,
    BackendGrpcProtocolError,
    BackendGrpcTimeoutError,
    BackendGrpcUnavailableError,
    BackendGrpcValidationError,
)
from services.shared.proto import calculator_pb2

ZIEL: Final[str] = "backend:50051"
UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
AUTH_WERT: Final[str] = "Bearer " + "testwert"
METHODE: Final[str] = "/calculator.CalculatorService/SubmitCalculation"
VALIDIERUNGS_DETAIL: Final[str] = "Division durch null ist nicht erlaubt."


class RequestNachricht(Protocol):
    """Typschnittstelle der dynamischen Proto-Request-Klasse."""

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str

    def SerializeToString(self) -> bytes:  # noqa: N802 - Proto-API-Name ist Vertrag
        """Serialisiert die Nachricht."""
        ...


class AntwortNachricht(Protocol):
    """Typschnittstelle der dynamischen Proto-Response-Klasse."""

    calculation_id: str
    status: str

    def SerializeToString(self) -> bytes:  # noqa: N802 - Proto-API-Name ist Vertrag
        """Serialisiert die Nachricht."""
        ...


@dataclass(frozen=True)
class GrpcAufruf:
    """Ein protokollierter Unary-Aufruf über den Fake-Kanal."""

    methode: str
    request: RequestNachricht
    metadata: tuple[tuple[str, str | bytes], ...]
    timeout: float | None


class FakeUnaryCall:
    """Benannter Unary-Aufruf: serialisiert wie grpc und protokolliert alles."""

    def __init__(
        self,
        kanal: FakeGrpcKanal,
        methode: str,
        request_serializer: Callable[[object], bytes] | None,
        response_deserializer: Callable[[bytes], object] | None,
    ) -> None:
        """Initialisiert den Aufruf mit Kanal, Methode und Serialisierern."""
        self._kanal = kanal
        self._methode = methode
        self._request_serializer = request_serializer
        self._response_deserializer = response_deserializer

    async def __call__(
        self,
        request: object,
        *,
        metadata: Sequence[tuple[str, str | bytes]] | None = None,
        timeout: float | None = None,  # noqa: ASYNC109 - grpc-API-Name ist Vertrag
        **kwargs: object,
    ) -> object:
        """Protokolliert den Aufruf und liefert Antwort oder konfigurierten Fehler."""
        if self._request_serializer is not None:
            request = _request_aus_bytes(self._request_serializer(request))
        self._kanal.aufrufe.append(
            GrpcAufruf(
                self._methode, cast("RequestNachricht", request), tuple(metadata or ()), timeout
            )
        )
        if self._kanal.fehler is not None:
            raise self._kanal.fehler
        if self._response_deserializer is not None:
            return self._response_deserializer(self._kanal.antwort.SerializeToString())
        return self._kanal.antwort


class FakeGrpcKanal:
    """Benannter grpc.aio-Kanal: liefert Aufruf-Attrappen ohne Netzwerk."""

    def __init__(
        self, antwort: AntwortNachricht | None = None, fehler: Exception | None = None
    ) -> None:
        """Initialisiert den Kanal mit Antwort und optionalem Fehler."""
        self.antwort = antwort if antwort is not None else _baue_antwort()
        self.fehler = fehler
        self.aufrufe: list[GrpcAufruf] = []
        self.geschlossen = 0

    def unary_unary(
        self,
        methode: str,
        request_serializer: Callable[[object], bytes] | None = None,
        response_deserializer: Callable[[bytes], object] | None = None,
    ) -> FakeUnaryCall:
        """Liefert die benannte Aufruf-Attrappe für die Methode."""
        return FakeUnaryCall(self, methode, request_serializer, response_deserializer)

    async def __aenter__(self) -> FakeGrpcKanal:
        """Betreten des Kontexts liefert den Kanal."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Verlassen des Kontexts verschluckt keine Ausnahme."""
        return False

    async def close(self) -> None:
        """Zählt das Schließen des Kanals."""
        self.geschlossen += 1


class FakeKanalFactory:
    """Benannte Factory: ersetzt ``grpc.aio.insecure_channel`` protokollierend."""

    def __init__(self, kanal: FakeGrpcKanal) -> None:
        """Initialisiert die Factory mit dem Kanal und dem Zielprotokoll."""
        self.kanal = kanal
        self.ziele: list[str] = []

    def __call__(self, target: str, *args: object, **kwargs: object) -> FakeGrpcKanal:
        """Protokolliert das Ziel und liefert den Kanal."""
        self.ziele.append(target)
        return self.kanal


def _request_aus_bytes(roh: bytes) -> RequestNachricht:
    """Deserialisiert Bytes in die dynamische Proto-Request-Klasse."""
    klasse = cast(
        "Callable[[bytes], RequestNachricht]",
        calculator_pb2.SubmitCalculationRequest.FromString,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    return klasse(roh)


def _baue_antwort(
    calculation_id: str = UUID_BEISPIEL, status: str = "accepted"
) -> AntwortNachricht:
    """Baut die dynamische Proto-Response-Klasse mit den gegebenen Feldern."""
    klasse = cast(
        "type[AntwortNachricht]",
        calculator_pb2.SubmitCalculationResponse,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    antwort = klasse()
    antwort.calculation_id = calculation_id
    antwort.status = status
    return antwort


def _patche_kanal(monkeypatch: pytest.MonkeyPatch, factory: FakeKanalFactory) -> None:
    """Ersetzt den Kanal-Aufbau im grpc-Modul und im Client-Modul (falls importiert)."""
    monkeypatch.setattr(grpc.aio, "insecure_channel", factory)
    monkeypatch.setattr(grpc_client_modul, "insecure_channel", factory, raising=False)


def _rpc_fehler(
    code: grpc.StatusCode, trailing: grpc.aio.Metadata | None = None, details: str = ""
) -> grpc.aio.AioRpcError:
    """Baut einen AioRpcError mit optionalem Trailing-Metadata."""
    # Die Laufzeit akzeptiert None; die Typ-Stub-Signatur ist enger.
    return grpc.aio.AioRpcError(
        code, grpc.aio.Metadata(), cast("grpc.aio.Metadata", trailing), details
    )


def _retry_details_bytes(verzoegerung: timedelta) -> bytes:
    """Serialisiert einen UNAVAILABLE-Status mit RetryInfo der gegebenen Dauer."""
    status = status_pb2.Status(code=grpc.StatusCode.UNAVAILABLE.value[0])
    status.details.add().Pack(  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
        error_details_pb2.RetryInfo(retry_delay=verzoegerung)
    )
    return status.SerializeToString()


def _unavailable_mit_retry(verzoegerung: timedelta) -> grpc.aio.AioRpcError:
    """Baut UNAVAILABLE mit ``grpc-status-details-bin`` aus der RetryInfo."""
    trailing = grpc.aio.Metadata(("grpc-status-details-bin", _retry_details_bytes(verzoegerung)))
    return _rpc_fehler(grpc.StatusCode.UNAVAILABLE, trailing)


async def _submit(client: BackendGrpcClient) -> None:
    """Schickt einen deterministischen Beispielauftrag ab."""
    await client.submit(
        calculation_id=UUID_BEISPIEL,
        operand_a="12.5",
        operator="+",
        operand_b="4",
        authorization=AUTH_WERT,
    )


async def test_submit_baut_request_metadata_und_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """Der Aufruf trägt Proto-Felder, authorization-Metadata und das Zeitlimit."""
    kanal = FakeGrpcKanal()
    factory = FakeKanalFactory(kanal)
    _patche_kanal(monkeypatch, factory)
    await _submit(BackendGrpcClient(ZIEL, 2.0))
    assert factory.ziele == [ZIEL]
    assert len(kanal.aufrufe) == 1
    aufruf = kanal.aufrufe[0]
    assert aufruf.methode == METHODE
    assert aufruf.request.calculation_id == UUID_BEISPIEL
    assert aufruf.request.operand_a == "12.5"
    assert aufruf.request.operator == "+"
    assert aufruf.request.operand_b == "4"
    assert aufruf.metadata == (("authorization", AUTH_WERT),)
    assert aufruf.timeout == 2.0


async def test_submit_abweichende_antwort_id_ist_protokollfehler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Eine Antwort mit fremder calculation_id löst BackendGrpcProtocolError aus."""
    kanal = FakeGrpcKanal(antwort=_baue_antwort(calculation_id="abweichende-id"))
    _patche_kanal(monkeypatch, FakeKanalFactory(kanal))
    with pytest.raises(BackendGrpcProtocolError):
        await _submit(BackendGrpcClient(ZIEL, 2.0))


async def test_submit_invalid_argument_ist_validierungsfehler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INVALID_ARGUMENT wird BackendGrpcValidationError mit Backend-Detail."""
    kanal = FakeGrpcKanal(
        fehler=_rpc_fehler(grpc.StatusCode.INVALID_ARGUMENT, details=VALIDIERUNGS_DETAIL)
    )
    _patche_kanal(monkeypatch, FakeKanalFactory(kanal))
    with pytest.raises(BackendGrpcValidationError) as excinfo:
        await _submit(BackendGrpcClient(ZIEL, 2.0))
    assert VALIDIERUNGS_DETAIL in str(excinfo.value)


@pytest.mark.parametrize(
    ("verzoegerung", "erwartet"),
    [
        (timedelta(seconds=2, milliseconds=300), 3),
        (timedelta(milliseconds=200), 1),
        (timedelta(seconds=4), 4),
        (timedelta(seconds=1, microseconds=1), 2),
    ],
    ids=["aufrunden", "minimum-1s", "exakt", "knapp-ueber-1s"],
)
async def test_submit_unavailable_retry_aus_retry_info(
    monkeypatch: pytest.MonkeyPatch, verzoegerung: timedelta, erwartet: int
) -> None:
    """UNAVAILABLE liefert Retry-After aufgerundet und mindestens 1 Sekunde."""
    kanal = FakeGrpcKanal(fehler=_unavailable_mit_retry(verzoegerung))
    _patche_kanal(monkeypatch, FakeKanalFactory(kanal))
    with pytest.raises(BackendGrpcUnavailableError) as excinfo:
        await _submit(BackendGrpcClient(ZIEL, 2.0))
    assert excinfo.value.retry_after_seconds == erwartet


@pytest.mark.parametrize("trailing", [None, grpc.aio.Metadata()], ids=["ohne", "leer"])
async def test_submit_unavailable_ohne_details_fallback_5(
    monkeypatch: pytest.MonkeyPatch, trailing: grpc.aio.Metadata | None
) -> None:
    """Fehlt die RetryInfo, gilt der Fallback von 5 Sekunden."""
    kanal = FakeGrpcKanal(fehler=_rpc_fehler(grpc.StatusCode.UNAVAILABLE, trailing))
    _patche_kanal(monkeypatch, FakeKanalFactory(kanal))
    with pytest.raises(BackendGrpcUnavailableError) as excinfo:
        await _submit(BackendGrpcClient(ZIEL, 2.0))
    assert excinfo.value.retry_after_seconds == 5


async def test_submit_deadline_exceeded_ist_timeout_fehler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DEADLINE_EXCEEDED wird BackendGrpcTimeoutError (Unavailable-Subklasse)."""
    kanal = FakeGrpcKanal(fehler=_rpc_fehler(grpc.StatusCode.DEADLINE_EXCEEDED))
    _patche_kanal(monkeypatch, FakeKanalFactory(kanal))
    with pytest.raises(BackendGrpcTimeoutError) as excinfo:
        await _submit(BackendGrpcClient(ZIEL, 2.0))
    assert isinstance(excinfo.value, BackendGrpcUnavailableError)
    assert excinfo.value.retry_after_seconds == 5


@pytest.mark.parametrize(
    "code",
    [
        grpc.StatusCode.UNAUTHENTICATED,
        grpc.StatusCode.PERMISSION_DENIED,
        grpc.StatusCode.INTERNAL,
    ],
    ids=["unauthenticated", "permission-denied", "internal"],
)
async def test_submit_statusfehler_ist_protokollfehler(
    monkeypatch: pytest.MonkeyPatch, code: grpc.StatusCode
) -> None:
    """UNAUTHENTICATED, PERMISSION_DENIED und INTERNAL werden Protokollfehler."""
    kanal = FakeGrpcKanal(fehler=_rpc_fehler(code))
    _patche_kanal(monkeypatch, FakeKanalFactory(kanal))
    with pytest.raises(BackendGrpcProtocolError):
        await _submit(BackendGrpcClient(ZIEL, 2.0))


@pytest.mark.parametrize(
    "fehler",
    [ConnectionError("Transport abgebrochen."), RuntimeError("Unerwarteter Fehler.")],
    ids=["transport", "unerwartet"],
)
async def test_submit_transport_und_unerwartete_fehler_ist_protokollfehler(
    monkeypatch: pytest.MonkeyPatch, fehler: Exception
) -> None:
    """Transport- und unerwartete Fehler werden BackendGrpcProtocolError."""
    kanal = FakeGrpcKanal(fehler=fehler)
    _patche_kanal(monkeypatch, FakeKanalFactory(kanal))
    with pytest.raises(BackendGrpcProtocolError):
        await _submit(BackendGrpcClient(ZIEL, 2.0))
