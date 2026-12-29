#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_mq_reader.py
# Testing: pytest tests/unit/test_frontend_mq_reader.py
# Frameworks: ruff, pytest, redis

"""Unit-Tests für den Redis-Stream-Leser des Frontend-BFF (TASK-61).

Geprüft werden der XREAD-Aufruf (Schlüssel, COUNT 1, BLOCK, Start-ID 0-0),
die Erfolgs- und Fehler-Payloads (Bytes und str), Timeout bei leerer Antwort
sowie ResultStreamError bei Redis-Fehlern, ungültigem Payload, fehlenden
Pflichtfeldern und unbekanntem Status. Alles über eine benannte Attrappe.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

import pytest

from services.frontend.mq_reader import (
    RESULT_STREAM_KEY_PREFIX,
    CalculationResult,
    ResultStreamError,
    ResultStreamReader,
    ResultStreamTimeoutError,
)

UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
SCHLUESSEL: Final[str] = RESULT_STREAM_KEY_PREFIX + UUID_BEISPIEL
CREATED_AT_WERT: Final[str] = "2026-12-28T10:00:00Z"
TRACEPARENT_WERT: Final[str] = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
OK_FELDER_BYTES: Final[dict[bytes, bytes]] = {
    b"status": b"ok",
    b"calculation_id": UUID_BEISPIEL.encode("utf-8"),
    b"operand_a": b"12.5",
    b"operator": b"+",
    b"operand_b": b"4",
    b"result": b"16.5",
    b"created_at": CREATED_AT_WERT.encode("utf-8"),
    b"traceparent": TRACEPARENT_WERT.encode("utf-8"),
}
OK_FELDER_STR: Final[dict[str, str]] = {
    "status": "ok",
    "calculation_id": UUID_BEISPIEL,
    "operand_a": "12.5",
    "operator": "+",
    "operand_b": "4",
    "result": "16.5",
    "created_at": CREATED_AT_WERT,
    "traceparent": TRACEPARENT_WERT,
}
ERROR_FELDER_BYTES: Final[dict[bytes, bytes]] = {
    b"status": b"error",
    b"error_code": b"INTERNAL_ERROR",
    b"detail": b"Berechnung fehlgeschlagen.",
    b"traceparent": TRACEPARENT_WERT.encode("utf-8"),
}
ERWARTETES_OK: Final[CalculationResult] = CalculationResult(
    status="ok",
    calculation_id=UUID_BEISPIEL,
    operand_a="12.5",
    operator="+",
    operand_b="4",
    result="16.5",
    created_at=CREATED_AT_WERT,
    traceparent=TRACEPARENT_WERT,
)


@dataclass(frozen=True)
class XreadAufruf:
    """Ein protokollierter XREAD-Aufruf."""

    streams: dict[str, str]
    count: int | None
    block: int | None


class FakeRedisStreamClient:
    """Benannter Redis-Client: beantwortet xread mit fester Antwort oder Fehler."""

    def __init__(self, antwort: object = None, fehler: Exception | None = None) -> None:
        """Initialisiert den Client mit Antwort und optionalem Fehler."""
        self.antwort = antwort
        self.fehler = fehler
        self.aufrufe: list[XreadAufruf] = []

    async def xread(
        self,
        streams: Mapping[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> object:
        """Protokolliert den Aufruf und liefert Antwort oder Fehler."""
        self.aufrufe.append(XreadAufruf(dict(streams), count, block))
        if self.fehler is not None:
            raise self.fehler
        return self.antwort


def _bytes_antwort(
    felder: dict[bytes, bytes],
) -> list[tuple[bytes, list[tuple[bytes, dict[bytes, bytes]]]]]:
    """Baut eine XREAD-Antwort mit Bytes-Feldern im redis-py-Format."""
    return [(SCHLUESSEL.encode("utf-8"), [(b"1700000000000-0", felder)])]


def _str_antwort(felder: dict[str, str]) -> list[tuple[str, list[tuple[str, dict[str, str]]]]]:
    """Baut eine XREAD-Antwort mit str-Feldern (decode_responses)."""
    return [(SCHLUESSEL, [("1700000000000-0", felder)])]


@pytest.mark.parametrize("timeout_ms", [5000, 250], ids=["default", "verkuerzt"])
async def test_consume_ruft_xread_mit_schluessel_count_block_auf(timeout_ms: int) -> None:
    """XREAD liest COUNT 1 BLOCK timeout_ms ab 0-0 genau vom Auftrags-Schlüssel."""
    client = FakeRedisStreamClient(antwort=_bytes_antwort(OK_FELDER_BYTES))
    reader = ResultStreamReader(client)
    await reader.consume(UUID_BEISPIEL, timeout_ms)
    assert client.aufrufe == [XreadAufruf({SCHLUESSEL: "0-0"}, 1, timeout_ms)]


async def test_consume_erfolg_bytes_payload() -> None:
    """Ein Erfolgs-Payload in Bytes wird vollständig zum CalculationResult."""
    client = FakeRedisStreamClient(antwort=_bytes_antwort(OK_FELDER_BYTES))
    ergebnis = await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)
    assert ergebnis == ERWARTETES_OK


async def test_consume_erfolg_str_payload() -> None:
    """Ein Erfolgs-Payload in str wird vollständig zum CalculationResult."""
    client = FakeRedisStreamClient(antwort=_str_antwort(OK_FELDER_STR))
    ergebnis = await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)
    assert ergebnis == ERWARTETES_OK


async def test_consume_error_payload_auch_ohne_calculation_id() -> None:
    """status=error liefert error_code/detail ohne calculation_id."""
    client = FakeRedisStreamClient(antwort=_bytes_antwort(ERROR_FELDER_BYTES))
    ergebnis = await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)
    assert ergebnis == CalculationResult(
        status="error",
        error_code="INTERNAL_ERROR",
        detail="Berechnung fehlgeschlagen.",
        traceparent=TRACEPARENT_WERT,
    )
    assert ergebnis.calculation_id is None


LEERE_ANTWORTEN: Final[list[object]] = [None, [], [(SCHLUESSEL.encode("utf-8"), [])]]


@pytest.mark.parametrize("antwort", LEERE_ANTWORTEN, ids=["none", "leere-liste", "leerer-stream"])
async def test_consume_leere_antwort_ist_timeout(antwort: object) -> None:
    """None oder eine leere XREAD-Antwort löst ResultStreamTimeoutError aus."""
    client = FakeRedisStreamClient(antwort=antwort)
    with pytest.raises(ResultStreamTimeoutError):
        await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)


async def test_consume_redis_fehler_ist_result_stream_error() -> None:
    """Eine Redis-Exception wird ResultStreamError."""
    client = FakeRedisStreamClient(fehler=ConnectionError("Redis nicht erreichbar."))
    with pytest.raises(ResultStreamError):
        await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)


@pytest.mark.parametrize(
    "antwort",
    [
        "kaputt",
        42,
        [(SCHLUESSEL.encode("utf-8"), [(b"1-0", b"keine-map")])],
    ],
    ids=["text", "zahl", "felder-keine-map"],
)
async def test_consume_ungueltiger_payload_ist_result_stream_error(antwort: object) -> None:
    """Ein strukturell ungültiger Payload löst ResultStreamError aus."""
    client = FakeRedisStreamClient(antwort=antwort)
    with pytest.raises(ResultStreamError):
        await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)


@pytest.mark.parametrize(
    "fehlendes_feld",
    [b"calculation_id", b"operand_a", b"operator", b"operand_b", b"result", b"created_at"],
    ids=["id", "operand-a", "operator", "operand-b", "result", "created-at"],
)
async def test_consume_fehlendes_pflichtfeld_ist_result_stream_error(
    fehlendes_feld: bytes,
) -> None:
    """Fehlt ein Pflichtfeld des Erfolgs-Payloads, wird ResultStreamError geworfen."""
    felder = {feld: wert for feld, wert in OK_FELDER_BYTES.items() if feld != fehlendes_feld}
    client = FakeRedisStreamClient(antwort=_bytes_antwort(felder))
    with pytest.raises(ResultStreamError):
        await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)


async def test_consume_unbekannter_status_ist_result_stream_error() -> None:
    """Ein unbekannter Stream-Status löst ResultStreamError aus."""
    client = FakeRedisStreamClient(antwort=_bytes_antwort({b"status": b"unbekannt"}))
    with pytest.raises(ResultStreamError):
        await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)


async def test_consume_error_ohne_error_code_ist_result_stream_error() -> None:
    """Fehlt im Fehler-Payload der error_code, wird ResultStreamError geworfen."""
    felder = {feld: wert for feld, wert in ERROR_FELDER_BYTES.items() if feld != b"error_code"}
    client = FakeRedisStreamClient(antwort=_bytes_antwort(felder))
    with pytest.raises(ResultStreamError):
        await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)


UNGUELTIG_UTF8: Final[bytes] = b"\xff\xfe"


@pytest.mark.parametrize(
    "feld",
    [b"result", b"created_at", b"traceparent"],
    ids=["pflichtfeld-result", "pflichtfeld-created-at", "optionales-traceparent"],
)
async def test_consume_ungueltiges_utf8_im_feldwert_ist_result_stream_error(
    feld: bytes,
) -> None:
    """F3b: Ungültiges UTF-8 in einem Feldwert wird ResultStreamError (HTTP 502).

    Der Dekodierfehler darf nicht als UnicodeDecodeError entkommen (HTTP 500).
    """
    felder = dict(OK_FELDER_BYTES)
    felder[feld] = UNGUELTIG_UTF8
    client = FakeRedisStreamClient(antwort=_bytes_antwort(felder))
    with pytest.raises(ResultStreamError):
        await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)


async def test_consume_ungueltiger_utf8_feldschluessel_kippt_nicht_mit_500() -> None:
    """F3b: Ein ungueltiger UTF-8-Zusatzschluessel (hier zuerst) wirft nie roh.

    Zulaessig sind ResultStreamError (HTTP 502) oder ein regulaeres Ergebnis;
    ein entkommender UnicodeDecodeError (HTTP 500) ist der Fehlerfall.
    """
    felder = {UNGUELTIG_UTF8: b"zusatz", **OK_FELDER_BYTES}
    client = FakeRedisStreamClient(antwort=_bytes_antwort(felder))
    try:
        ergebnis = await ResultStreamReader(client).consume(UUID_BEISPIEL, 5000)
    except ResultStreamError:
        return
    assert ergebnis == ERWARTETES_OK
