#!/usr/bin/env python3
# Linting: ruff check services/frontend/mq_reader.py
# Testing: pytest tests/unit/test_frontend_api.py
# Frameworks: ruff, pytest
"""Abruf asynchroner Berechnungsergebnisse aus Redis Streams."""

from typing import Protocol, runtime_checkable
from uuid import UUID

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode, Tracer
from pydantic import ValidationError
from redis.exceptions import RedisError

from services.shared.models import CalculationRecord, Operator
from services.shared.otel import span_link_from_traceparent


class ResultTimeoutError(TimeoutError):
    """Innerhalb des ``XREAD``-Blocks wurde kein Ergebnis veröffentlicht."""


class BackendComputationError(RuntimeError):
    """Das Backend hat im Stream einen Fehlerstatus veröffentlicht."""


class ResultStreamUnavailableError(RuntimeError):
    """Der Redis-Stream konnte nicht gelesen werden."""


@runtime_checkable
class ResultStreamClient(Protocol):
    """Minimaler Redis-Client für ``XREAD`` und ``PING``."""

    async def xread(
        self,
        streams: dict[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> list[tuple[str, list[tuple[str, dict[str, str]]]]] | None:
        """Liest Stream-Einträge optional blockierend."""
        ...

    async def ping(self) -> bool:
        """Prüft die Redis-Erreichbarkeit."""
        ...


@runtime_checkable
class ResultStreamReaderProtocol(Protocol):
    """Schnittstelle für den blockierenden Ergebnisabruf."""

    async def await_result(
        self,
        calculation_id: UUID,
        timeout_ms: int = 5000,
    ) -> CalculationRecord:
        """Wartet auf das Ergebnis einer Berechnung."""
        ...

    async def ping(self) -> bool:
        """Prüft die Redis-Erreichbarkeit."""
        ...


def _text(value: object) -> str:
    """Normalisiert einen Redis-Feldwert zu ``str``."""
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return "" if value is None else str(value)


def _required(fields: dict[str, str], key: str) -> str:
    """Liest ein Pflichtfeld aus dem Stream-Payload.

    Raises:
        BackendComputationError: Wenn das Feld fehlt.
    """
    value = fields.get(key)
    if value is None or value == "":
        raise BackendComputationError(f"MQ-Payload enthält kein Feld '{key}'.")
    return value


class ResultStreamReader:
    """Liest pro Berechnung genau einen Eintrag aus ``calc:result:<uuid>``."""

    def __init__(self, client: ResultStreamClient, tracer: Tracer | None = None) -> None:
        """Speichert Redis-Client und optionalen Tracer.

        Args:
            client: Redis-Client mit ``XREAD``/``PING``.
            tracer: Optionaler Tracer; sonst wird der globale Tracer genutzt.
        """
        self._client = client
        self._tracer = tracer if tracer is not None else trace.get_tracer(__name__)

    async def await_result(
        self,
        calculation_id: UUID,
        timeout_ms: int = 5000,
    ) -> CalculationRecord:
        """Wartet blockierend auf das Ergebnis einer Berechnung.

        Args:
            calculation_id: UUID, die den Stream-Key bestimmt.
            timeout_ms: ``BLOCK``-Timeout in Millisekunden.

        Returns:
            Der veröffentlichte Berechnungsdatensatz.

        Raises:
            ResultTimeoutError: Wenn der Block ohne Eintrag abläuft.
            BackendComputationError: Wenn das Backend ``status=error`` meldet
                oder Pflichtfelder fehlen.
            ResultStreamUnavailableError: Wenn Redis nicht erreichbar ist.
        """
        key = f"calc:result:{calculation_id}"
        try:
            response = await self._client.xread({key: "0-0"}, count=1, block=timeout_ms)
        except (RedisError, OSError) as exc:
            raise ResultStreamUnavailableError(
                "Der Redis-Stream konnte nicht gelesen werden."
            ) from exc
        if not response:
            raise ResultTimeoutError(
                f"Kein Ergebnis für calculation_id {calculation_id} innerhalb von {timeout_ms} ms."
            )

        _, entries = response[0]
        if not entries:
            raise ResultTimeoutError(
                f"Kein Ergebnis für calculation_id {calculation_id} innerhalb von {timeout_ms} ms."
            )
        raw_fields = entries[0][1]
        fields = {str(field): _text(value) for field, value in raw_fields.items()}
        traceparent = fields.get("traceparent", "")
        links = span_link_from_traceparent(traceparent)

        with self._tracer.start_as_current_span(
            "frontend.result.consume",
            links=links,
        ) as span:
            span.set_attribute("calculation.id", str(calculation_id))
            status = fields.get("status", "")
            if status != "ok":
                detail = fields.get("detail") or "Berechnung fehlgeschlagen"
                span.set_status(Status(StatusCode.ERROR, detail))
                raise BackendComputationError(detail)

            record = _build_record(fields)
            span.set_attribute("calculation.result", record.result)
            return record

    async def ping(self) -> bool:
        """Prüft die Redis-Erreichbarkeit ohne Exception nach außen."""
        try:
            return bool(await self._client.ping())
        except (RedisError, OSError):
            return False


def _cast_operator(value: str) -> Operator:
    """Validiert den Operator aus dem MQ-Payload gegen das Domänen-Literal."""
    if value == "+":
        return "+"
    if value == "-":
        return "-"
    if value == "*":
        return "*"
    if value == "/":
        return "/"
    raise BackendComputationError(f"MQ-Payload enthält einen unbekannten Operator: {value!r}")


def _build_record(fields: dict[str, str]) -> CalculationRecord:
    """Baut einen Datensatz aus Stream-Feldern und meldet Validierungsfehler.

    Args:
        fields: Entschlüsselte Felder des Redis-Stream-Eintrags.

    Returns:
        Der validierte Berechnungsdatensatz.

    Raises:
        BackendComputationError: Wenn Pflichtfelder fehlen oder die Werte die
            Domänenvalidierung nicht bestehen.
    """
    try:
        return CalculationRecord(
            calculation_id=_required(fields, "calculation_id"),
            operand_a=_required(fields, "operand_a"),
            operator=_cast_operator(_required(fields, "operator")),
            operand_b=_required(fields, "operand_b"),
            result=_required(fields, "result"),
            created_at=_required(fields, "created_at"),
        )
    except ValidationError as exc:
        raise BackendComputationError("MQ-Payload enthält ungültige Berechnungsfelder.") from exc
