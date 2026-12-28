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
from typing import Final, Literal, Protocol

RESULT_STREAM_KEY_PREFIX: Final[str] = "calc:result:"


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


class ResultStreamReader:
    """Redis-Implementierung des ``ResultStreamReaderProtocol`` (TASK-61)."""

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
            NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
        """
        raise NotImplementedError("TASK-61: noch nicht implementiert")
