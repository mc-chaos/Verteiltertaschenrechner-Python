#!/usr/bin/env python3
# Linting: ruff check services/frontend/soap_client.py
# Testing: pytest tests/unit/test_frontend_soap_client.py
# Frameworks: ruff, pytest
"""Asynchroner SOAP-1.1-Client vom Frontend zum Backend."""

from typing import Protocol, runtime_checkable

import httpx

from services.shared.models import SubmitCalculationCommand
from services.shared.soap_protocol import (
    SOAP_ACTION_SUBMIT,
    SoapEnvelopeError,
    build_submit_request_xml,
    parse_submit_response_or_fault,
)


class SoapTransportError(RuntimeError):
    """Der HTTP-Transport zum SOAP-Backend ist fehlgeschlagen."""


def _retry_after_seconds(value: str | None) -> int | None:
    """Liest einen positiven ``Retry-After``-Sekundenwert, sonst ``None``."""
    if value is None:
        return None
    try:
        seconds = int(value.strip())
    except ValueError:
        return None
    return seconds if seconds >= 1 else None


@runtime_checkable
class BackendSoapClientProtocol(Protocol):
    """Schnittstelle für den synchronen ``SubmitCalculation``-SOAP-Aufruf."""

    async def submit_calculation(
        self,
        cmd: SubmitCalculationCommand,
        bearer_token: str,
    ) -> None:
        """Übermittelt einen Berechnungsauftrag mit Bearer-Token und bestätigt die Annahme."""
        ...


class BackendSoapClient:
    """Sendet SOAP-1.1-Envelopes an ``POST /ws/calculator`` des Backends."""

    def __init__(self, client: httpx.AsyncClient, endpoint_url: str) -> None:
        """Speichert HTTP-Client und SOAP-Endpunkt.

        Args:
            client: Async-HTTP-Client mit den geforderten SOAP-Timeouts.
            endpoint_url: Vollständige URL des SOAP-Endpunkts.
        """
        self._client = client
        self._endpoint_url = endpoint_url

    @property
    def http_client(self) -> httpx.AsyncClient:
        """Liefert den verwendeten HTTP-Client inklusive konfiguriertem Timeout."""
        return self._client

    async def submit_calculation(
        self,
        cmd: SubmitCalculationCommand,
        bearer_token: str,
    ) -> None:
        """Übermittelt einen Auftrag samt Bearer-Token und prüft ``202 Accepted``.

        Args:
            cmd: Bereits validierter Berechnungsauftrag.
            bearer_token: Kurzlebiges, vom Frontend ausgestelltes RS256-Token.

        Raises:
            SoapClientFaultError: Wenn das Backend einen SOAP-Fault oder einen
                fachlichen Fehlerstatus meldet.
            SoapEnvelopeError: Wenn die Antwort strukturell ungültig ist, eine
                andere ``calculation_id`` enthält oder nicht ``202`` ist.
            SoapTransportError: Wenn die HTTP-Verbindung fehlschlägt.
        """
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"{SOAP_ACTION_SUBMIT}"',
            "Authorization": f"Bearer {bearer_token}",
        }
        try:
            response = await self._client.post(
                self._endpoint_url,
                content=build_submit_request_xml(cmd),
                headers=headers,
            )
        except httpx.HTTPError as exc:
            raise SoapTransportError(
                f"SOAP-Aufruf an {self._endpoint_url} ist fehlgeschlagen."
            ) from exc

        accepted_id = parse_submit_response_or_fault(
            response.status_code,
            response.content,
            retry_after=_retry_after_seconds(response.headers.get("retry-after")),
        )
        if accepted_id != cmd.calculation_id:
            raise SoapEnvelopeError(
                "Die SOAP-Antwort bestätigt eine andere calculation_id als gesendet."
            )
        if response.status_code != 202:
            raise SoapEnvelopeError(
                f"Das Backend hat HTTP {response.status_code} statt 202 zurückgegeben."
            )
