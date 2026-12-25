#!/usr/bin/env python3
# Linting: ruff check services/backend/mq_publisher.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Redis-Streams-Veröffentlichung von Berechnungsergebnissen."""

from typing import Protocol
from uuid import UUID

from redis.asyncio import Redis

from services.shared.models import CalculationRecord

_RESULT_STREAM_PREFIX = "calc:result:"
_RESULT_EXPIRE_SECONDS = 60
_MAX_STREAM_LENGTH = 1


class ResultStreamPublisherProtocol(Protocol):
    """Schnittstelle zum Veröffentlichen von Erfolgs- und Fehlermeldungen."""

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Veröffentlicht ein erfolgreiches Berechnungsergebnis."""
        ...

    async def publish_error(
        self,
        calculation_id: UUID,
        detail: str,
        traceparent: str,
    ) -> None:
        """Veröffentlicht einen internen Berechnungsfehler."""
        ...


class ResultStreamPublisher:
    """Schreibt genau einen Ergebnisdatensatz pro ``calculation_id`` in Redis."""

    def __init__(self, client: Redis) -> None:
        """Speichert den asynchronen Redis-Client.

        Args:
            client: Verbundener ``redis.asyncio``-Client.
        """
        self._client = client

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Schreibt das Erfolgsergebnis mit ``status=ok`` und setzt die TTL.

        Args:
            record: Persistierter Datensatz mit allen String-Repräsentationen.
            traceparent: W3C-``traceparent`` des Backend-Spans für den Span-Link.
        """
        stream_key = f"{_RESULT_STREAM_PREFIX}{record.calculation_id}"
        fields = {
            "status": "ok",
            "calculation_id": str(record.calculation_id),
            "operand_a": record.operand_a,
            "operator": record.operator,
            "operand_b": record.operand_b,
            "result": record.result,
            "created_at": record.created_at,
            "traceparent": traceparent,
        }
        await self._write_with_ttl(stream_key, fields)

    async def _write_with_ttl(self, stream_key: str, fields: dict[str, str]) -> None:
        """Schreibt Stream-Eintrag und TTL atomar in einer Redis-Transaktion.

        ``MULTI/EXEC`` stellt sicher, dass kein Eintrag ohne TTL zurückbleibt.

        Args:
            stream_key: Vollständiger Schlüssel des Ergebnis-Streams.
            fields: Feld-Wert-Paare des einzelnen Stream-Eintrags.
        """
        pipeline = self._client.pipeline(transaction=True)
        pipeline.xadd(
            stream_key,
            fields,  # pyright: ignore[reportArgumentType]
            maxlen=_MAX_STREAM_LENGTH,
            approximate=False,
        )
        pipeline.expire(stream_key, _RESULT_EXPIRE_SECONDS)
        await pipeline.execute()

    async def publish_error(
        self,
        calculation_id: UUID,
        detail: str,
        traceparent: str,
    ) -> None:
        """Schreibt einen internen Fehler mit ``status=error`` und setzt die TTL.

        Args:
            calculation_id: UUID des fehlgeschlagenen Auftrags.
            detail: Deutschsprachige Fehlerbeschreibung.
            traceparent: W3C-``traceparent`` des Backend-Spans für den Span-Link.
        """
        stream_key = f"{_RESULT_STREAM_PREFIX}{calculation_id}"
        fields = {
            "status": "error",
            "error_code": "INTERNAL_ERROR",
            "detail": detail,
            "traceparent": traceparent,
        }
        await self._write_with_ttl(stream_key, fields)
