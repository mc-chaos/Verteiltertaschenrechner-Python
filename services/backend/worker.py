#!/usr/bin/env python3
# Linting: ruff check services/backend/worker.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, opentelemetry

"""Asynchrone Abarbeitung von Berechnungsaufträgen.

Der Worker nimmt validierte Aufträge entgegen, führt sie als ``asyncio``-Tasks
aus (Dispatch an calcops → DB-Insert → MQ-Publish) und begrenzt die Last über
eine Semaphore und ein Pending-Limit. Der OpenTelemetry-Kontext wird beim
Einplanen erfasst und im Task wiederhergestellt.
"""

from __future__ import annotations

import asyncio
import logging
import time
from decimal import Decimal
from typing import Final, Protocol

from opentelemetry import context as otel_context
from opentelemetry import trace as otel_trace
from opentelemetry.context import Context
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from services.backend.calc_client import CalculationClientProtocol
from services.backend.mq_publisher import ResultStreamPublisherProtocol
from services.backend.repository import CalculationRepositoryProtocol
from services.backend.telemetry import DISPATCH_SPAN_NAME, OPERATOR_SERVICE_NAMES
from services.shared.decimal_math import format_decimal_fixed
from services.shared.models import CalculationRecord, SubmitCalculationCommand
from services.shared.otel import current_traceparent

_UEBERLAST_MELDUNG: Final[str] = (
    "Der Worker ist ausgelastet: die Warteschlange der Berechnungen ist voll."
)
_FEHLER_DETAIL: Final[str] = "Berechnung fehlgeschlagen"


class WorkerOverloadedError(RuntimeError):
    """Signalisiert, dass das Pending-Limit des Workers erschöpft ist."""


class CalculationWorkerProtocol(Protocol):
    """Vertrag für die asynchrone Abarbeitung von Berechnungsaufträgen."""

    def schedule(self, command: SubmitCalculationCommand, owner_sub: str, owner_name: str) -> None:
        """Plant einen validierten Auftrag zur asynchronen Abarbeitung ein.

        Args:
            command: Der validierte Berechnungsauftrag.
            owner_sub: Die stabile Identität des Eigentümers.
            owner_name: Der Anzeigename des Eigentümers.

        Raises:
            WorkerOverloadedError: Wenn das Pending-Limit erschöpft ist.
        """
        ...

    async def drain(self) -> None:
        """Wartet, bis alle eingeplanten Tasks abgeschlossen sind."""
        ...


class CalculationWorker:
    """``asyncio``-Implementierung des ``CalculationWorkerProtocol``.

    Führt jeden Auftrag als eigenen Task aus. Die Gleichzeitigkeit begrenzt
    eine ``asyncio.Semaphore`` (``max_concurrency``), die Zahl wartender
    Aufträge das Pending-Limit ``max_pending``. Der aktive
    OpenTelemetry-Kontext wird beim Einplanen erfasst und im Task per
    ``attach``/``detach`` wiederhergestellt.

    Attributes:
        repository: Persistiert erfolgreiche Ergebnisse.
        publisher: Veröffentlicht Ergebnisse und Fehler im MQ-Stream.
        calc_client: Leitet Berechnungen an calcops-Services weiter.
        tracer: Optionaler Tracer für den ``calculator.dispatch``-Span.
        max_concurrency: Gleichzeitige Berechnungen (Semaphore).
        max_pending: Maximale Anzahl wartender Aufträge.
        calculations_counter: Optionaler Zähler
            ``calculator.backend.calculations``.
        compute_duration: Optionales Histogramm
            ``calculator.backend.compute.duration``.
        logger: Optionaler Logger für Fehler im Publish.

    Beispiel:
        >>> worker = CalculationWorker(
        ...     repository=repository,
        ...     publisher=publisher,
        ...     calc_client=calc_client,
        ... )
    """

    def __init__(
        self,
        repository: CalculationRepositoryProtocol,
        publisher: ResultStreamPublisherProtocol,
        calc_client: CalculationClientProtocol,
        tracer: Tracer | None = None,
        *,
        max_concurrency: int = 16,
        max_pending: int = 128,
        calculations_counter: Counter | None = None,
        compute_duration: Histogram | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """Initialisiert den Worker mit seinen Abhängigkeiten.

        Args:
            repository: Persistiert erfolgreiche Ergebnisse.
            publisher: Veröffentlicht Ergebnisse und Fehler im MQ-Stream.
            calc_client: Leitet Berechnungen an calcops-Services weiter.
            tracer: Optionaler Tracer für den ``calculator.dispatch``-Span.
            max_concurrency: Gleichzeitige Berechnungen (Semaphore).
            max_pending: Maximale Anzahl wartender Aufträge.
            calculations_counter: Optionaler Zähler
                ``calculator.backend.calculations``.
            compute_duration: Optionales Histogramm
                ``calculator.backend.compute.duration``.
            logger: Optionaler Logger für Fehler im Publish.
        """
        self._repository = repository
        self._publisher = publisher
        self._calc_client = calc_client
        self._tracer = tracer if tracer is not None else otel_trace.get_tracer(__name__)
        self._max_concurrency = max_concurrency
        self._max_pending = max_pending
        self._calculations_counter = calculations_counter
        self._compute_duration = compute_duration
        self._logger = logger if logger is not None else logging.getLogger(__name__)
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._tasks: set[asyncio.Task[None]] = set()

    def schedule(self, command: SubmitCalculationCommand, owner_sub: str, owner_name: str) -> None:
        """Plant einen validierten Auftrag zur asynchronen Abarbeitung ein.

        Args:
            command: Der validierte Berechnungsauftrag.
            owner_sub: Die stabile Identität des Eigentümers.
            owner_name: Der Anzeigename des Eigentümers.

        Raises:
            WorkerOverloadedError: Wenn das Pending-Limit erschöpft ist.
        """
        if len(self._tasks) >= self._max_pending:
            raise WorkerOverloadedError(_UEBERLAST_MELDUNG)
        parent_context = otel_context.get_current()
        task = asyncio.create_task(self._run(command, owner_sub, owner_name, parent_context))
        self._tasks.add(task)
        task.add_done_callback(self._task_done)

    async def drain(self) -> None:
        """Wartet, bis alle eingeplanten Tasks abgeschlossen sind."""
        tasks = list(self._tasks)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()

    def _task_done(self, task: asyncio.Task[None]) -> None:
        """Entfernt einen abgeschlossenen Task und loggt unerwartete Fehler."""
        self._tasks.discard(task)
        if task.cancelled():
            return
        exception = task.exception()
        if exception is not None:
            self._logger.error("Unerwarteter Fehler in der Berechnung.", exc_info=exception)

    async def _run(
        self,
        command: SubmitCalculationCommand,
        owner_sub: str,
        owner_name: str,
        parent_context: Context,
    ) -> None:
        """Stellt den OTel-Kontext wieder her und führt den Auftrag aus."""
        ctx_handle = otel_context.attach(parent_context)
        try:
            await self._ausfuehren(command, owner_sub, owner_name)
        finally:
            otel_context.detach(ctx_handle)

    async def _ausfuehren(
        self, command: SubmitCalculationCommand, owner_sub: str, owner_name: str
    ) -> None:
        """Dispatcht, persistiert und veröffentlicht einen Auftrag samt Telemetrie."""
        started = time.perf_counter()
        operator = command.operator
        attributes = {
            "calculation.id": str(command.calculation_id),
            "calculation.operator": operator,
            "calculation.service": OPERATOR_SERVICE_NAMES[operator],
        }
        with self._tracer.start_as_current_span(DISPATCH_SPAN_NAME, attributes=attributes) as span:
            status = await self._bearbeite(command, owner_sub, owner_name, span)
        self._record_metrics(operator, status, started)

    async def _bearbeite(
        self,
        command: SubmitCalculationCommand,
        owner_sub: str,
        owner_name: str,
        span: Span,
    ) -> str:
        """Führt Dispatch, Insert und Publish aus und liefert ``ok``/``error``.

        Args:
            command: Der validierte Berechnungsauftrag.
            owner_sub: Die stabile Identität des Eigentümers.
            owner_name: Der Anzeigename des Eigentümers.
            span: Der aktive ``calculator.dispatch``-Span.

        Returns:
            ``"ok"`` bei Erfolg, ``"error"`` bei Dispatch-, Decimal- oder
            Insert-Fehler.
        """
        try:
            async with self._semaphore:
                ergebnis_string = await self._calc_client.compute(
                    command.operator,
                    format_decimal_fixed(command.operand_a),
                    format_decimal_fixed(command.operand_b),
                )
                decimal_result = Decimal(ergebnis_string)
                created_at = await self._repository.insert_calculation(
                    command, decimal_result, owner_sub, owner_name
                )
        except Exception as error:
            span.set_status(Status(StatusCode.ERROR))
            span.record_exception(error)
            self._logger.exception("Berechnung fehlgeschlagen.")
            await self._publisher.publish_error(
                command.calculation_id, _FEHLER_DETAIL, current_traceparent()
            )
            return "error"
        record = CalculationRecord(
            calculation_id=command.calculation_id,
            operand_a=format_decimal_fixed(command.operand_a),
            operator=command.operator,
            operand_b=format_decimal_fixed(command.operand_b),
            result=ergebnis_string,
            created_at=created_at,
        )
        try:
            await self._publisher.publish_success(record, current_traceparent())
        except Exception:
            self._logger.exception("Veröffentlichung des Ergebnisses fehlgeschlagen.")
        return "ok"

    def _record_metrics(self, operator: str, status: str, started: float) -> None:
        """Schreibt Zähler und Dauer-Histogramm, sofern Instrumente gesetzt sind."""
        if self._compute_duration is not None:
            self._compute_duration.record(
                (time.perf_counter() - started) * 1000.0, {"operator": operator}
            )
        if self._calculations_counter is not None:
            self._calculations_counter.add(1, {"operator": operator, "status": status})
