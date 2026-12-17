#!/usr/bin/env python3
# Linting: ruff check services/backend/calc_client.py
# Testing: pytest tests/unit/test_calc_client.py
# Frameworks: ruff, pytest
"""HTTP-Client für den Dispatch an die calcops-Microservices.

Der Client sendet Berechnungsaufträge als JSON an die vier internen
Rechen-Services und liefert den formatierten Ergebnis-String zurück.
Transportfehler, Zeitüberschreitungen und ``5xx``-Antworten werden mit
Backoff wiederholt; ``4xx``-Antworten werden ohne Wiederholung abgebildet.
"""

import asyncio
from collections.abc import Mapping
from typing import Protocol

import httpx

from services.shared.models import Operator

_PER_ATTEMPT_TIMEOUT_SECONDS = 1.2
_BACKOFF_SECONDS = (0.15, 0.4)


class CalculationUnavailableError(RuntimeError):
    """Signalisiert, dass keine Berechnung über die calcops-Services möglich war."""


class CalculationClientProtocol(Protocol):
    """Schnittstelle zum Weiterleiten eines Berechnungsauftrags."""

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Leitet den Auftrag weiter und liefert den formatierten Ergebnis-String."""
        ...


class BearerCalculationClientProtocol(CalculationClientProtocol, Protocol):
    """Erweiterte Schnittstelle, die ein Bearer-Token annehmen kann."""

    async def compute(
        self,
        operator: Operator,
        operand_a: str,
        operand_b: str,
        bearer_token: str | None = None,
    ) -> str:
        """Leitet den Auftrag mit optionalem Bearer-Token weiter."""
        ...


class _RetryableServerError(Exception):
    """Internes Signal für wiederholbare ``5xx``-Antworten des calcops-Service."""


class HttpCalculationClient:
    """Leitet Berechnungen über HTTP/JSON an die calcops-Services weiter."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        endpoints: Mapping[Operator, str],
        *,
        max_attempts: int = 3,
    ) -> None:
        """Speichert Client, Endpunkt-Zuordnung und die maximale Versuchszahl.

        Args:
            client: Wiederverwendbarer ``httpx.AsyncClient``.
            endpoints: Zuordnung jedes Operators auf seine Endpunkt-URL.
            max_attempts: Maximale Anzahl an Versuchen (1 bis 3).
        """
        self._client = client
        self._endpoints = dict(endpoints)
        self._max_attempts = max_attempts

    async def compute(
        self,
        operator: Operator,
        operand_a: str,
        operand_b: str,
        bearer_token: str | None = None,
    ) -> str:
        """Leitet einen Auftrag weiter und liefert den Ergebnis-String.

        Args:
            operator: Ziel-Operator (``+``, ``-``, ``*`` oder ``/``).
            operand_a: Erster Operand als Festkomma-String.
            operand_b: Zweiter Operand als Festkomma-String.
            bearer_token: Optionales calcops-Access-Token für den
                ``Authorization``-Header; ohne Angabe bleibt er weg.

        Returns:
            Der vom Service formatierte Ergebnis-String.

        Raises:
            CalculationUnavailableError: Wenn der Service nicht erreichbar ist,
                mehrfach fehlschlägt oder die Anfrage ablehnt.
        """
        url = self._endpoints[operator]
        payload = {"operand_a": operand_a, "operand_b": operand_b}
        for attempt in range(self._max_attempts):
            try:
                return await self._request_once(url, payload, bearer_token)
            except (_RetryableServerError, httpx.TransportError, TimeoutError) as exc:
                if attempt < self._max_attempts - 1:
                    await asyncio.sleep(_BACKOFF_SECONDS[attempt])
                    continue
                raise CalculationUnavailableError(
                    f"Berechnungs-Service nicht erreichbar: {url}"
                ) from exc
        raise CalculationUnavailableError(f"Berechnungs-Service nicht erreichbar: {url}")

    async def _request_once(
        self,
        url: str,
        payload: dict[str, str],
        bearer_token: str | None,
    ) -> str:
        """Führt genau einen HTTP-Versuch mit hartem Zeitlimit aus.

        Args:
            url: Ziel-Endpunkt des calcops-Service.
            payload: JSON-Payload mit den beiden Operanden-Feldern.
            bearer_token: Optionales Access-Token für den Bearer-Header.

        Returns:
            Der Ergebnis-String aus einer erfolgreichen ``200``-Antwort.

        Raises:
            _RetryableServerError: Bei einer ``5xx``-Antwort.
            CalculationUnavailableError: Bei einer ``4xx``-Antwort.
        """
        headers = {"Authorization": f"Bearer {bearer_token}"} if bearer_token is not None else None
        async with asyncio.timeout(_PER_ATTEMPT_TIMEOUT_SECONDS):
            response = await self._client.post(url, json=payload, headers=headers)
        if response.status_code >= 500:
            raise _RetryableServerError(f"HTTP {response.status_code}")
        if response.status_code >= 400:
            raise CalculationUnavailableError(
                f"Berechnungs-Service lehnt die Anfrage ab (HTTP {response.status_code})."
            )
        return str(response.json()["result"])
