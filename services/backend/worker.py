#!/usr/bin/env python3
# Linting: ruff check services/backend/worker.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Asynchroner Berechnungs-Worker mit DB-vor-MQ-Reihenfolge und OTel-Kontext."""

import asyncio
import logging

from opentelemetry import context as otel_context
from opentelemetry.context import Context
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from services.backend.mq_publisher import ResultStreamPublisherProtocol
from services.backend.repository import CalculationRepositoryProtocol
from services.shared.decimal_math import (
    compute_result,
    format_decimal_fixed,
    format_utc_timestamp,
)
from services.shared.models import CalculationRecord, SubmitCalculationCommand
from services.shared.otel import current_traceparent

logger = logging.getLogger(__name__)

_COMPUTE_SPAN_NAME = "calculator.compute"
_ERROR_DETAIL = "Berechnung fehlgeschlagen"


class WorkerOverloadedError(RuntimeError):
    """Signalisiert eine volle In-Flight-Warteschlange des Berechnungs-Workers."""


class CalculationWorker:
    """Führt angenommene SOAP-Aufträge als abschließende Hintergrund-Tasks aus.

    Der Worker hält eine gemeinsame Task-Referenzmenge, überträgt den beim
    Scheduling aktiven OTel-Kontext explizit in die Coroutine und persistiert
    Ergebnisse vor der Veröffentlichung im Redis-Stream.
    """

    def __init__(
        self,
        repository: CalculationRepositoryProtocol,
        publisher: ResultStreamPublisherProtocol,
        tracer: Tracer,
        tasks: set[asyncio.Task[None]],
        *,
        max_concurrency: int = 16,
        max_pending: int = 128,
    ) -> None:
        """Speichert Abhängigkeiten und die Task-Referenzmenge.

        Args:
            repository: Persistenz-Schnittstelle für Berechnungen.
            publisher: MQ-Schnittstelle für Ergebnis- und Fehlermeldungen.
            tracer: Tracer für den ``calculator.compute``-Span.
            tasks: Gemeinsame Menge laufender Hintergrund-Tasks.
            max_concurrency: Maximale gleichzeitige DB-/MQ-Ausführungen.
            max_pending: Maximale Anzahl angenommener, noch laufender Tasks.
        """
        self._repository = repository
        self._publisher = publisher
        self._tracer = tracer
        self._tasks = tasks
        self._max_pending = max_pending
        self._semaphore = asyncio.Semaphore(max_concurrency)

    def schedule(self, cmd: SubmitCalculationCommand) -> None:
        """Startet die Berechnung und überträgt den aktuellen OTel-Kontext.

        Args:
            cmd: Bereits synchron validierter Berechnungsauftrag.

        Raises:
            WorkerOverloadedError: Wenn die In-Flight-Warteschlange voll ist.
        """
        if len(self._tasks) >= self._max_pending:
            raise WorkerOverloadedError(
                "Der Berechnungsdienst ist ausgelastet; bitte später erneut versuchen."
            )
        context = otel_context.get_current()
        task: asyncio.Task[None] = asyncio.create_task(self._run(cmd, context))
        self._tasks.add(task)
        task.add_done_callback(self._on_task_done)

    def _on_task_done(self, task: asyncio.Task[None]) -> None:
        """Entfernt die Task aus der Referenzmenge und protokolliert Unerwartetes.

        Args:
            task: Abgeschlossene Hintergrund-Task.
        """
        self._tasks.discard(task)
        if task.cancelled():
            return
        exception = task.exception()
        if exception is not None:
            logger.error(
                "Hintergrund-Task des Berechnungs-Workers ist unerwartet gescheitert.",
                exc_info=exception,
            )

    async def drain(self) -> None:
        """Wartet alle aktuell laufenden Hintergrund-Tasks ab."""
        tasks = list(self._tasks)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self, cmd: SubmitCalculationCommand, context: Context) -> None:
        """Berechnet, persistiert und veröffentlicht einen Auftrag.

        Args:
            cmd: Validierter Berechnungsauftrag.
            context: Beim Scheduling erfasster OTel-Kontext.
        """
        token = otel_context.attach(context)
        try:
            with self._tracer.start_as_current_span(_COMPUTE_SPAN_NAME) as span:
                span.set_attribute("calculation.id", str(cmd.calculation_id))
                span.set_attribute("calculation.operator", cmd.operator)
                async with self._semaphore:
                    await self._execute(span, cmd)
        finally:
            otel_context.detach(token)

    async def _execute(self, span: Span, cmd: SubmitCalculationCommand) -> None:
        """Führt Berechnung, Persistenz und Veröffentlichung seriell begrenzt aus.

        Args:
            span: Aktiver ``calculator.compute``-Span.
            cmd: Validierter Berechnungsauftrag.
        """
        try:
            result = compute_result(cmd.operand_a, cmd.operator, cmd.operand_b)
        except Exception as exc:
            await self._fail(span, exc, cmd, "Berechnung fehlgeschlagen.")
            return

        try:
            created_at = await self._repository.insert_calculation(cmd, result)
        except Exception as exc:
            await self._fail(
                span,
                exc,
                cmd,
                "Berechnung konnte nicht persistiert werden.",
            )
            return

        try:
            record = CalculationRecord(
                calculation_id=cmd.calculation_id,
                operand_a=format_decimal_fixed(cmd.operand_a),
                operator=cmd.operator,
                operand_b=format_decimal_fixed(cmd.operand_b),
                result=format_decimal_fixed(result),
                created_at=format_utc_timestamp(created_at),
            )
        except Exception as exc:
            await self._fail(
                span,
                exc,
                cmd,
                "Berechnungsergebnis konnte nicht formatiert werden.",
            )
            return

        try:
            await self._publisher.publish_success(record, current_traceparent())
        except Exception:
            logger.exception(
                "Berechnungsergebnis konnte nicht im Redis-Stream veröffentlicht werden."
            )

    async def _fail(
        self,
        span: Span,
        exc: Exception,
        cmd: SubmitCalculationCommand,
        message: str,
    ) -> None:
        """Protokolliert einen Worker-Fehler und veröffentlicht die Fehlermeldung.

        Args:
            span: Aktiver ``calculator.compute``-Span.
            exc: Ursprüngliche Ausnahme.
            cmd: Betroffener Berechnungsauftrag.
            message: Deutschsprachige Log-Beschreibung.
        """
        span.record_exception(exc)
        span.set_status(Status(StatusCode.ERROR, message))
        logger.error(message, exc_info=exc)
        try:
            await self._publisher.publish_error(
                cmd.calculation_id,
                _ERROR_DETAIL,
                current_traceparent(),
            )
        except Exception:
            logger.exception("Fehlermeldung konnte nicht im Redis-Stream veröffentlicht werden.")
