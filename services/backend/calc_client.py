#!/usr/bin/env python3
# Linting: ruff check services/backend/calc_client.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""HTTP-Client für die Weiterleitung von Berechnungen an calcops-Services.

Der Worker des Backends ruft ``await client.compute(operator, a, b)`` auf und
erhält den bereits formatierten Ergebnis-String des Ziel-Service. Das Modul
enthält ein Protokoll und eine ``httpx``-Implementierung mit Retry und
Fehlerabbildung.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Final, Protocol

import httpx

from services.shared.decimal_math import Operator

_NICHT_VERFUEGBAR: Final = "Keine Berechnung über calcops-Services möglich."

_PHASEN_TIMEOUT: Final = httpx.Timeout(connect=0.4, read=0.8, write=0.8, pool=0.4)

_HARTE_GRENZE: Final = 1.2

_BACKOFF_NACH_ERSTEM: Final = 0.15

_BACKOFF_NACH_ZWEITEM: Final = 0.4

# Transportfehler, Zeitüberschreitungen und 5xx-Antworten werden wiederholt;
# 4xx und unbrauchbare Antworten nicht (siehe Spec 2026-12-09, Abschnitt 4.2).
_RETRYABLE_EXCEPTIONS: Final[tuple[type[Exception], ...]] = (
    httpx.TransportError,
    httpx.TimeoutException,
    TimeoutError,
    httpx.HTTPStatusError,
)


class CalculationUnavailableError(RuntimeError):
    """Signalisiert, dass keine Berechnung über calcops-Services möglich war.

    Wird ausgelöst, wenn alle Versuche ausgeschöpft sind oder der Ziel-Service
    mit HTTP ``4xx`` antwortet.
    """


class CalculationClientProtocol(Protocol):
    """Vertrag für Clients, die Berechnungen an calcops-Services weiterleiten.

    Implementierungen liefern den formatierten Ergebnis-String des
    Ziel-Service zurück; der Worker übernimmt ihn unverändert für den
    Berechnungsdatensatz und den MQ-Payload.
    """

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Leitet einen Auftrag weiter und liefert den formatierten Ergebnis-String.

        Args:
            operator: Einer der Operatoren ``+``, ``-``, ``*`` oder ``/``.
            operand_a: Erster Operand als Festkomma-String.
            operand_b: Zweiter Operand als Festkomma-String.

        Returns:
            Der vom Ziel-Service formatierte Ergebnis-String.

        Raises:
            CalculationUnavailableError: Wenn die Berechnung über keinen der
                Versuche möglich war.
        """
        ...


class HttpCalculationClient:
    """HTTP-Implementierung des ``CalculationClientProtocol``.

    Sendet den Auftrag per ``POST`` an den Endpunkt des jeweiligen Operators
    und wiederholt den Versuch bei Transportfehlern, Zeitüberschreitungen und
    HTTP-``5xx``-Antworten. Antworten mit HTTP ``4xx`` werden nicht
    wiederholt.

    Attributes:
        client: Der injizierte ``httpx.AsyncClient``.
        endpoints: Mapping von Operator auf die Endpunkt-URL des zugehörigen
            calcops-Service.
        max_attempts: Höchstzahl der Versuche pro Berechnung (``1`` bis ``3``).

    Beispiel:
        >>> import httpx
        >>> client = HttpCalculationClient(
        ...     httpx.AsyncClient(),
        ...     {"+": "http://calc-add:8002/compute"},
        ...     max_attempts=3,
        ... )
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoints: Mapping[Operator, str],
        *,
        max_attempts: int = 3,
    ) -> None:
        """Initialisiert den HTTP-Client für den Backend-Dispatch.

        Args:
            client: Ein ``httpx.AsyncClient``, über den die ``POST``-Requests
                laufen; Tests können hier einen ASGI-Transport injizieren.
            endpoints: Mapping von Operator auf die Endpunkt-URL des
                zugehörigen calcops-Service.
            max_attempts: Höchstzahl der Versuche pro Berechnung; erlaubt ist
                eine Ganzzahl von ``1`` bis ``3``.

        Raises:
            ValueError: Wenn ``max_attempts`` außerhalb von ``1`` bis ``3``
                liegt.

        Beispiel:
            >>> import httpx
            >>> client = HttpCalculationClient(
            ...     httpx.AsyncClient(),
            ...     {"+": "http://calc-add:8002/compute"},
            ...     max_attempts=3,
            ... )
        """
        if not 1 <= max_attempts <= 3:
            raise ValueError("max_attempts muss eine Ganzzahl von 1 bis 3 sein.")
        self._client = client
        self._endpoints = endpoints
        self._max_attempts = max_attempts

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Berechnet ``operand_a <operator> operand_b`` über einen calcops-Service.

        Sendet ``POST`` mit dem JSON-Body ``{"operand_a": ..., "operand_b": ...}``
        an ``endpoints[operator]``. Pro Versuch gelten Phasen-Timeouts (Connect
        ``0,4 s``, Read ``0,8 s``, Write ``0,8 s``, Pool ``0,4 s``) sowie eine
        harte Obergrenze von ``1,2 s`` via ``asyncio.timeout``. Wiederholt wird
        ausschließlich bei Transportfehlern, Zeitüberschreitungen und
        HTTP-``5xx``; auf ``4xx`` wird nicht erneut versucht. Der Backoff
        beträgt ``150 ms`` nach dem ersten und ``400 ms`` nach dem zweiten
        Fehlversuch. Nach ausgeschöpften Versuchen oder einer ``4xx``-Antwort
        wird ``CalculationUnavailableError`` ausgelöst.

        Args:
            operator: Einer der Operatoren ``+``, ``-``, ``*`` oder ``/``.
            operand_a: Erster Operand als Festkomma-String.
            operand_b: Zweiter Operand als Festkomma-String.

        Returns:
            Der Wert von ``response.json()["result"]`` als ``str``.

        Raises:
            CalculationUnavailableError: Wenn die Berechnung nach allen
                Versuchen oder wegen einer ``4xx``-Antwort nicht möglich war.

        Beispiel:
            >>> await client.compute("+", "12.5", "4")
            '16.5'
        """
        for attempt in range(1, self._max_attempts + 1):
            try:
                return await self._post_once(operator, operand_a, operand_b)
            except _RETRYABLE_EXCEPTIONS as exc:
                if attempt == self._max_attempts:
                    raise CalculationUnavailableError(_NICHT_VERFUEGBAR) from exc
                backoff = _BACKOFF_NACH_ERSTEM if attempt == 1 else _BACKOFF_NACH_ZWEITEM
                await asyncio.sleep(backoff)
        raise CalculationUnavailableError(_NICHT_VERFUEGBAR)

    async def _post_once(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Führt genau einen ``POST``-Versuch aus und liefert den Ergebnis-String.

        Args:
            operator: Einer der Operatoren ``+``, ``-``, ``*`` oder ``/``.
            operand_a: Erster Operand als Festkomma-String.
            operand_b: Zweiter Operand als Festkomma-String.

        Returns:
            Der Wert von ``response.json()["result"]`` als ``str``.

        Raises:
            CalculationUnavailableError: Bei einer ``4xx``-Antwort oder wenn
                die Antwort keinen String ``result`` enthält.
            httpx.TransportError: Bei Transportfehlern (wiederholbar).
            TimeoutError: Wenn die harte Obergrenze von ``1,2 s`` greift.
        """
        async with asyncio.timeout(_HARTE_GRENZE):
            response = await self._client.post(
                self._endpoints[operator],
                json={"operand_a": operand_a, "operand_b": operand_b},
                timeout=_PHASEN_TIMEOUT,
            )
        if 400 <= response.status_code < 500:
            raise CalculationUnavailableError(_NICHT_VERFUEGBAR)
        if response.status_code >= 500:
            response.raise_for_status()
        result: object = response.json().get("result")
        if not isinstance(result, str):
            raise CalculationUnavailableError(_NICHT_VERFUEGBAR)
        return result
