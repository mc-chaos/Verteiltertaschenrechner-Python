#!/usr/bin/env python3
# Linting: ruff check services/backend/mq_publisher.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, redis

"""Veröffentlichung von Ergebnissen in Redis Streams.

Nach erfolgreichem Datenbank-Commit stellt der Worker das Ergebnis unter dem
Schlüssel ``calc:result:<calculation_id>`` bereit. ``XADD`` und ``EXPIRE``
laufen gemeinsam in einer transaktionalen Pipeline und damit atomar; der
Stream-Eintrag verfällt nach 60 Sekunden.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, Protocol
from uuid import UUID

from services.shared.decimal_math import format_utc_timestamp
from services.shared.models import CalculationRecord

RESULT_STREAM_KEY_PREFIX: Final[str] = "calc:result:"
RESULT_TTL_SECONDS: Final[int] = 60
RESULT_ERROR_CODE: Final[str] = "INTERNAL_ERROR"


class RedisPipeline(Protocol):
    """Struktureller Vertrag für eine Redis-Pipeline (``redis.asyncio``)."""

    def xadd(
        self,
        name: str,
        fields: Mapping[str, str],
        *,
        maxlen: int,
        approximate: bool,
    ) -> object:
        """Reiht einen ``XADD``-Befehl in die Pipeline ein.

        Args:
            name: Der Stream-Schlüssel.
            fields: Die Feld/Wert-Paare des Stream-Eintrags.
            maxlen: Die maximale Länge des Streams (hier ``1``).
            approximate: Ob ``maxlen`` approximativ gelten darf.

        Returns:
            Das Pipeline-Objekt (für weitere Befehle) oder ein Platzhalter.
        """
        ...

    def expire(self, name: str, time: int) -> object:
        """Reiht einen ``EXPIRE``-Befehl in die Pipeline ein.

        Args:
            name: Der Schlüssel, dessen TTL gesetzt wird.
            time: Die Ablaufzeit in Sekunden.

        Returns:
            Das Pipeline-Objekt oder ein Platzhalter.
        """
        ...

    async def execute(self) -> object:
        """Führt die gesammelten Pipeline-Befehle aus.

        Returns:
            Die Liste der Einzelergebnisse der Pipeline.
        """
        ...


class RedisClient(Protocol):
    """Struktureller Vertrag für einen Redis-Client (``redis.asyncio``)."""

    def pipeline(self, transaction: bool = True) -> RedisPipeline:
        """Eröffnet eine (transaktionale) Pipeline.

        Args:
            transaction: Ob die Befehle atomar via ``MULTI``/``EXEC`` laufen.

        Returns:
            Eine ``RedisPipeline``-Instanz.
        """
        ...


class ResultStreamPublisherProtocol(Protocol):
    """Vertrag für das Veröffentlichen von Ergebnis-Stream-Einträgen."""

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Veröffentlicht ein erfolgreiches Ergebnis in den Stream.

        Args:
            record: Der persistierte Berechnungsdatensatz.
            traceparent: Der W3C-``traceparent`` für die Trace-Korrelation.
        """
        ...

    async def publish_error(
        self,
        calculation_id: UUID,
        detail: str,
        traceparent: str,
    ) -> None:
        """Veröffentlicht ein Fehlerereignis in den Stream.

        Args:
            calculation_id: Die ID der fehlgeschlagenen Berechnung.
            detail: Die deutsche Detailmeldung des Fehlers.
            traceparent: Der W3C-``traceparent`` für die Trace-Korrelation.
        """
        ...


class ResultStreamPublisher:
    """Redis-Implementierung des ``ResultStreamPublisherProtocol``.

    Veröffentlicht unter dem Schlüssel ``calc:result:<calculation_id>`` mit
    einer transaktionalen Pipeline: ``xadd(key, fields, maxlen=1,
    approximate=False)`` und ``expire(key, 60)``, gefolgt von ``execute()``.

    Attributes:
        client: Der injizierte Redis-Client.
    """

    def __init__(self, client: RedisClient) -> None:
        """Initialisiert den Publisher mit dem Redis-Client.

        Args:
            client: Der Redis-Client, über den die Stream-Einträge laufen.

        Beispiel:
            >>> publisher = ResultStreamPublisher(client)
        """
        self._client = client

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Veröffentlicht ein erfolgreiches Ergebnis in den Stream.

        Die Erfolg-Felder sind ``status=ok``, ``calculation_id``,
        ``operand_a``, ``operator``, ``operand_b``, ``result``, ``created_at``
        (UTC-ISO mit ``Z`` via ``format_utc_timestamp``) und ``traceparent``.

        Args:
            record: Der persistierte Berechnungsdatensatz.
            traceparent: Der W3C-``traceparent`` für die Trace-Korrelation.

        Beispiel:
            >>> import asyncio
            >>> asyncio.run(publisher.publish_success(record, "00-...-...-01"))
        """
        key = RESULT_STREAM_KEY_PREFIX + str(record.calculation_id)
        fields: dict[str, str] = {
            "status": "ok",
            "calculation_id": str(record.calculation_id),
            "operand_a": record.operand_a,
            "operator": record.operator,
            "operand_b": record.operand_b,
            "result": record.result,
            "created_at": format_utc_timestamp(record.created_at),
            "traceparent": traceparent,
        }
        pipeline = self._client.pipeline(transaction=True)
        pipeline.xadd(key, fields, maxlen=1, approximate=False)
        pipeline.expire(key, RESULT_TTL_SECONDS)
        await pipeline.execute()

    async def publish_error(
        self,
        calculation_id: UUID,
        detail: str,
        traceparent: str,
    ) -> None:
        """Veröffentlicht ein Fehlerereignis in den Stream.

        Die Fehler-Felder sind ``status=error``, ``error_code=INTERNAL_ERROR``,
        ``detail`` und ``traceparent``; ein ``calculation_id``-Feld wird nicht
        gesetzt.

        Args:
            calculation_id: Die ID der fehlgeschlagenen Berechnung.
            detail: Die deutsche Detailmeldung des Fehlers.
            traceparent: Der W3C-``traceparent`` für die Trace-Korrelation.

        Beispiel:
            >>> import asyncio
            >>> asyncio.run(
            ...     publisher.publish_error(UUID("..."), "Berechnung fehlgeschlagen", "00-...")
            ... )
        """
        key = RESULT_STREAM_KEY_PREFIX + str(calculation_id)
        fields: dict[str, str] = {
            "status": "error",
            "error_code": RESULT_ERROR_CODE,
            "detail": detail,
            "traceparent": traceparent,
        }
        pipeline = self._client.pipeline(transaction=True)
        pipeline.xadd(key, fields, maxlen=1, approximate=False)
        pipeline.expire(key, RESULT_TTL_SECONDS)
        await pipeline.execute()
