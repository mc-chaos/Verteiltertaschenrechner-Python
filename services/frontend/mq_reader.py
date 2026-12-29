#!/usr/bin/env python3
# Linting: ruff check services/frontend/mq_reader.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, redis

"""Abholung von Berechnungsergebnissen aus Redis Streams.

Das Modul liest das Ergebnis eines Berechnungsauftrags per ``XREAD COUNT 1
BLOCK <timeout_ms> STREAMS calc:result:<calculation_id> 0-0`` und bildet
Stream-Zustände (Erfolg, Fehler, Timeout) auf ``CalculationResult`` beziehungsweise
auf die Fehlertypen ``ResultStreamTimeoutError`` und ``ResultStreamError`` ab.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal, Protocol, cast

RESULT_STREAM_KEY_PREFIX: Final[str] = "calc:result:"
_ERFOLG_PFLICHTFELDER: Final[tuple[str, ...]] = (
    "calculation_id",
    "operand_a",
    "operator",
    "operand_b",
    "result",
    "created_at",
)
_UNGUELTIGE_ANTWORT: Final[str] = "Die XREAD-Antwort hat ein ungültiges Format."


class ResultStreamTimeoutError(Exception):
    """``XREAD`` blockierte bis zum Timeout ohne Eintrag → ``HTTP 504``."""


class ResultStreamError(Exception):
    """Redis-, Parse- oder Pflichtfeld-Fehler beim Lesen → ``HTTP 502``."""


@dataclass(frozen=True)
class CalculationResult:
    """Ein aus dem Redis-Stream gelesenes Berechnungsergebnis.

    Attributes:
        status: Der Stream-Status ``ok`` (Erfolg) oder ``error`` (Fehler).
        calculation_id: Die UUID des Auftrags (nur bei Erfolg gesetzt).
        operand_a: Erster Operand als String (nur bei Erfolg).
        operator: Der Operator (nur bei Erfolg).
        operand_b: Zweiter Operand als String (nur bei Erfolg).
        result: Das formatierte Ergebnis (nur bei Erfolg).
        created_at: Der UTC-Zeitstempel mit ``Z`` (nur bei Erfolg).
        error_code: Der Fehlercode (nur bei ``status="error"``).
        detail: Die deutsche Fehlermeldung (nur bei ``status="error"``).
        traceparent: Der W3C-``traceparent`` für die Trace-Korrelation.

    Beispiel:
        >>> CalculationResult(status="ok", result="16.5")
        CalculationResult(status='ok', calculation_id=None, operand_a=None, operator=None, operand_b=None, result='16.5', created_at=None, error_code=None, detail=None, traceparent=None)
    """

    status: Literal["ok", "error"]
    calculation_id: str | None = None
    operand_a: str | None = None
    operator: str | None = None
    operand_b: str | None = None
    result: str | None = None
    created_at: str | None = None
    error_code: str | None = None
    detail: str | None = None
    traceparent: str | None = None


class RedisStreamClient(Protocol):
    """Struktureller Vertrag für einen Redis-Client mit blockierendem ``xread``."""

    async def xread(
        self,
        streams: Mapping[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> object:
        """Liest Stream-Einträge (blockierend bei gesetztem ``block``).

        Args:
            streams: Zuordnung von Stream-Schlüssel auf Start-ID (``0-0``).
            count: Maximale Anzahl gelesener Einträge (hier ``1``).
            block: Blockierzeit in Millisekunden.

        Returns:
            Die rohe ``xread``-Antwort oder ``None`` bei Timeout.
        """
        ...


class ResultStreamReaderProtocol(Protocol):
    """Vertrag für das Abholen eines Ergebnisses aus dem Redis-Stream."""

    async def consume(self, calculation_id: str, timeout_ms: int) -> CalculationResult:
        """Wartet blockierend auf das Ergebnis einer Berechnung.

        Args:
            calculation_id: Die UUID des Auftrags (Stream-Schlüssel-Suffix).
            timeout_ms: Die Blockierzeit in Millisekunden.

        Returns:
            Das gelesene ``CalculationResult``.

        Raises:
            ResultStreamTimeoutError: Wenn innerhalb von ``timeout_ms`` kein
                Eintrag eintrifft.
            ResultStreamError: Bei Redis-, Parse- oder Pflichtfeld-Fehlern.
        """
        ...


def _als_str(value: object) -> str | None:
    """Dekodiert ein Redis-Feld (``bytes`` oder ``str``) zu ``str``.

    Args:
        value: Der rohe Feldwert.

    Returns:
        Den dekodierten String oder ``None`` bei anderem Typ.

    Raises:
        ResultStreamError: Wenn Bytes keine gültige UTF-8-Kodierung tragen.
    """
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ResultStreamError("Der Stream enthält ungültige UTF-8-Bytes.") from error
    if isinstance(value, str):
        return value
    return None


def _feld(fields: Mapping[object, object], name: str) -> str | None:
    """Liest ein Feld anhand seines Namens (Schlüssel als ``bytes`` oder ``str``).

    Args:
        fields: Die Feld/Wert-Zuordnung des Stream-Eintrags.
        name: Der gesuchte Feldname.

    Returns:
        Den dekodierten Wert oder ``None``, wenn das Feld fehlt oder untypisch ist.
    """
    for key, value in fields.items():
        if _als_str(key) == name:
            return _als_str(value)
    return None


def _erster_eintrag(raw: object) -> Mapping[object, object] | None:
    """Extrahiert die Felder des ersten Eintrags oder ``None`` bei leerer Antwort.

    Args:
        raw: Die rohe ``xread``-Antwort.

    Returns:
        Die Feld/Wert-Zuordnung des ersten Eintrags oder ``None`` bei Timeout.

    Raises:
        ResultStreamError: Bei strukturell ungültiger Antwort.
    """
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ResultStreamError(_UNGUELTIGE_ANTWORT)
    if not raw:
        return None
    stream = cast("list[object]", raw)[0]
    if not isinstance(stream, (tuple, list)):
        raise ResultStreamError(_UNGUELTIGE_ANTWORT)
    teile = cast("list[object]", stream)
    if len(teile) != 2:
        raise ResultStreamError(_UNGUELTIGE_ANTWORT)
    eintraege = teile[1]
    if not isinstance(eintraege, list):
        raise ResultStreamError(_UNGUELTIGE_ANTWORT)
    if not eintraege:
        return None
    eintrag = cast("object", eintraege[0])
    if not isinstance(eintrag, (tuple, list)):
        raise ResultStreamError(_UNGUELTIGE_ANTWORT)
    teile2 = cast("list[object]", eintrag)
    if len(teile2) != 2:
        raise ResultStreamError(_UNGUELTIGE_ANTWORT)
    felder = teile2[1]
    if not isinstance(felder, Mapping):
        raise ResultStreamError(_UNGUELTIGE_ANTWORT)
    return cast("Mapping[object, object]", felder)


def _parse_result(felder: Mapping[object, object]) -> CalculationResult:
    """Baut das ``CalculationResult`` aus den Stream-Feldern.

    Args:
        felder: Die Feld/Wert-Zuordnung des Stream-Eintrags.

    Returns:
        Das gelesene ``CalculationResult``.

    Raises:
        ResultStreamError: Bei fehlenden Pflichtfeldern oder unbekanntem Status.
    """
    status = _feld(felder, "status")
    if status == "ok":
        werte = {name: _feld(felder, name) for name in _ERFOLG_PFLICHTFELDER}
        if any(wert is None for wert in werte.values()):
            raise ResultStreamError("Dem Erfolgs-Payload fehlt ein Pflichtfeld.")
        return CalculationResult(
            status="ok",
            calculation_id=werte["calculation_id"],
            operand_a=werte["operand_a"],
            operator=werte["operator"],
            operand_b=werte["operand_b"],
            result=werte["result"],
            created_at=werte["created_at"],
            traceparent=_feld(felder, "traceparent"),
        )
    if status == "error":
        error_code = _feld(felder, "error_code")
        if error_code is None:
            raise ResultStreamError("Dem Fehler-Payload fehlt der error_code.")
        return CalculationResult(
            status="error",
            error_code=error_code,
            detail=_feld(felder, "detail"),
            traceparent=_feld(felder, "traceparent"),
        )
    raise ResultStreamError("Unbekannter Stream-Status.")


class ResultStreamReader:
    """Redis-Implementierung des ``ResultStreamReaderProtocol``."""

    def __init__(self, client: RedisStreamClient) -> None:
        """Initialisiert den Leser mit dem Redis-Client.

        Args:
            client: Der Redis-Client, über den ``xread`` läuft.
        """
        self._client = client

    async def consume(self, calculation_id: str, timeout_ms: int) -> CalculationResult:
        """Wartet blockierend auf das Ergebnis einer Berechnung.

        Args:
            calculation_id: Die UUID des Auftrags.
            timeout_ms: Die Blockierzeit in Millisekunden.

        Returns:
            Das gelesene ``CalculationResult``.

        Raises:
            ResultStreamTimeoutError: Wenn innerhalb von ``timeout_ms`` kein
                Eintrag eintrifft.
            ResultStreamError: Bei Redis-, Parse- oder Pflichtfeld-Fehlern.
        """
        key = RESULT_STREAM_KEY_PREFIX + calculation_id
        try:
            raw = await self._client.xread(streams={key: "0-0"}, count=1, block=timeout_ms)
        except Exception as error:
            raise ResultStreamError(str(error)) from error
        felder = _erster_eintrag(raw)
        if felder is None:
            raise ResultStreamTimeoutError("Kein Ergebnis innerhalb des Zeitlimits.")
        return _parse_result(felder)
