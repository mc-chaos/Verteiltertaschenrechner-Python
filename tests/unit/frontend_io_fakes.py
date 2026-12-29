#!/usr/bin/env python3
# Linting: ruff check tests/unit/frontend_io_fakes.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, grpcio, protobuf, httpx

"""Benannte Transport-Attrappen für die Frontend-Tests (TASK-61).

Das Modul bündelt die netzfreien Ersatzklassen für den gRPC-Kanal
(``grpc.aio.insecure_channel``) und den httpx-Client (``httpx.AsyncClient``),
damit Client-, Gateway- und Verdrahtungstests dieselben Fakes nutzen.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Final, Protocol, cast

import httpx

from services.shared.proto import calculator_pb2

UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"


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


def request_aus_bytes(roh: bytes) -> RequestNachricht:
    """Deserialisiert Bytes in die dynamische Proto-Request-Klasse."""
    klasse = cast(
        "Callable[[bytes], RequestNachricht]",
        calculator_pb2.SubmitCalculationRequest.FromString,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    return klasse(roh)


def baue_antwort(calculation_id: str = UUID_BEISPIEL, status: str = "accepted") -> AntwortNachricht:
    """Baut die dynamische Proto-Response-Klasse mit den gegebenen Feldern."""
    klasse = cast(
        "type[AntwortNachricht]",
        calculator_pb2.SubmitCalculationResponse,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )
    antwort = klasse()
    antwort.calculation_id = calculation_id
    antwort.status = status
    return antwort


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
            request = request_aus_bytes(self._request_serializer(request))
        nachricht = cast("RequestNachricht", request)
        self._kanal.aufrufe.append(
            GrpcAufruf(self._methode, nachricht, tuple(metadata or ()), timeout)
        )
        if self._kanal.fehler is not None:
            raise self._kanal.fehler
        antwort = self._kanal.antwort
        if self._kanal.echo_id:
            antwort = baue_antwort(calculation_id=nachricht.calculation_id)
        if self._response_deserializer is not None:
            return self._response_deserializer(antwort.SerializeToString())
        return antwort


class FakeGrpcKanal:
    """Benannter grpc.aio-Kanal: liefert Aufruf-Attrappen ohne Netzwerk."""

    def __init__(
        self,
        antwort: AntwortNachricht | None = None,
        fehler: Exception | None = None,
        echo_id: bool = False,
    ) -> None:
        """Initialisiert den Kanal mit Antwort, Fehler und ID-Echo-Modus.

        ``echo_id`` beantwortet jeden Aufruf mit der ``calculation_id`` der
        Anfrage (für API-Tests mit frisch erzeugten UUIDs).
        """
        self.antwort = antwort if antwort is not None else baue_antwort()
        self.fehler = fehler
        self.echo_id = echo_id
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


@dataclass(frozen=True)
class HttpxAufruf:
    """Ein protokollierter httpx-Aufruf der Gateway-Tests."""

    methode: str
    url: str
    body: bytes | None
    headers: dict[str, str]


class FakeHttpxAntwort:
    """Benannte httpx-Antwort ohne Netzwerk."""

    def __init__(self, status_code: int, content: bytes, headers: dict[str, str]) -> None:
        """Initialisiert die Antwort mit Status, Body und Headern."""
        self.status_code = status_code
        self.content = content
        self.headers = httpx.Headers(headers)


class HttpxProtokoll:
    """Gemeinsames Aufrufprotokoll und Antwortvorgabe der httpx-Attrappen."""

    def __init__(
        self, antwort: FakeHttpxAntwort | None = None, fehler: Exception | None = None
    ) -> None:
        """Initialisiert das Protokoll mit Antwort und optionalem Fehler."""
        self.antwort = antwort if antwort is not None else FakeHttpxAntwort(200, b"{}", {})
        self.fehler = fehler
        self.aufrufe: list[HttpxAufruf] = []
        self.konstruktor_aufrufe: list[dict[str, object]] = []


class FakeHttpxClient:
    """Benannter httpx.AsyncClient-Ersatz: protokolliert post/request."""

    def __init__(self, protokoll: HttpxProtokoll) -> None:
        """Initialisiert den Client mit dem gemeinsamen Protokoll."""
        self._protokoll = protokoll
        self.geschlossen = 0

    async def __aenter__(self) -> FakeHttpxClient:
        """Betreten des Kontexts liefert den Client."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Verlassen des Kontexts verschluckt keine Ausnahme."""
        return False

    async def aclose(self) -> None:
        """Zählt das Schließen des Clients."""
        self.geschlossen += 1

    async def post(self, url: str, **kwargs: object) -> FakeHttpxAntwort:
        """Protokolliert einen POST-Aufruf."""
        return self._protokolliere("POST", url, kwargs)

    async def request(self, methode: str, url: str, **kwargs: object) -> FakeHttpxAntwort:
        """Protokolliert einen Aufruf mit expliziter Methode."""
        return self._protokolliere(methode, url, kwargs)

    def _protokolliere(self, methode: str, url: str, kwargs: dict[str, object]) -> FakeHttpxAntwort:
        """Zeichnet Methode, URL, Body und Header auf und antwortet."""
        inhalt = kwargs.get("content")
        if inhalt is None:
            inhalt = kwargs.get("data")
        headers = cast("dict[str, str] | None", kwargs.get("headers"))
        self._protokoll.aufrufe.append(
            HttpxAufruf(
                methode,
                url,
                cast("bytes | None", inhalt),
                {name.lower(): wert for name, wert in (headers or {}).items()},
            )
        )
        if self._protokoll.fehler is not None:
            raise self._protokoll.fehler
        return self._protokoll.antwort


class FakeHttpxClientFactory:
    """Benannte Factory: ersetzt ``httpx.AsyncClient`` protokollierend."""

    def __init__(self, protokoll: HttpxProtokoll) -> None:
        """Initialisiert die Factory mit dem gemeinsamen Protokoll."""
        self._protokoll = protokoll

    def __call__(self, *args: object, **kwargs: object) -> FakeHttpxClient:
        """Protokolliert die Konstruktor-Argumente und liefert den Client."""
        self._protokoll.konstruktor_aufrufe.append(kwargs)
        return FakeHttpxClient(self._protokoll)
