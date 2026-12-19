#!/usr/bin/env python3
# Linting: ruff check services/backend/worker.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Asynchroner Berechnungs-Worker mit DB-vor-MQ-Reihenfolge und OTel-Kontext."""

import asyncio
import logging
import time
from decimal import Decimal
from typing import cast

from opentelemetry import context as otel_context
from opentelemetry.context import Context
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.trace import Span, Status, StatusCode, Tracer

from services.backend.calc_client import (
    BearerCalculationClientProtocol,
    CalculationClientProtocol,
)
from services.backend.config import BackendSettings
from services.backend.mq_publisher import ResultStreamPublisherProtocol
from services.backend.repository import CalculationRepositoryProtocol
from services.backend.token_exchange import TokenExchangerProtocol
from services.shared.decimal_math import format_decimal_fixed, format_utc_timestamp
from services.shared.models import CalculationRecord, SubmitCalculationCommand
from services.shared.otel import current_traceparent

_module_logger = logging.getLogger(__name__)

_DISPATCH_SPAN_NAME = "calculator.dispatch"
_ERROR_DETAIL = "Berechnung fehlgeschlagen"

_SERVICE_BY_OPERATOR: dict[str, str] = {
    "+": "calc-add",
    "-": "calc-sub",
    "*": "calc-mul",
    "/": "calc-div",
}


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
        meter_provider: MeterProvider | None = None,
        calculations_counter: Counter | None = None,
        logger: logging.Logger | None = None,
        calc_client: CalculationClientProtocol | None = None,
        token_exchanger: TokenExchangerProtocol | None = None,
    ) -> None:
        """Speichert Abhängigkeiten und die Task-Referenzmenge.

        Args:
            repository: Persistenz-Schnittstelle für Berechnungen.
            publisher: MQ-Schnittstelle für Ergebnis- und Fehlermeldungen.
            tracer: Tracer für den ``calculator.dispatch``-Span.
            tasks: Gemeinsame Menge laufender Hintergrund-Tasks.
            max_concurrency: Maximale gleichzeitige DB-/MQ-Ausführungen.
            max_pending: Maximale Anzahl angenommener, noch laufender Tasks.
            meter_provider: Optionaler MeterProvider für Custom-Metriken.
            calculations_counter: Optionaler, bereits registrierter Zähler für
                ``calculator.backend.calculations``; sonst wird er aus dem
                MeterProvider erzeugt.
            logger: Optionaler Logger; sonst der Modul-Logger.
            calc_client: Optionaler Client für den Dispatch an die calcops-Services.
            token_exchanger: Optionaler Tausch-Client für das calcops-Token.
        """
        self._repository = repository
        self._publisher = publisher
        self._tracer = tracer
        self._tasks = tasks
        self._max_pending = max_pending
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._logger = logger if logger is not None else _module_logger
        self._calc_client = calc_client
        self._token_exchanger = token_exchanger
        self._calculations_counter = calculations_counter
        self._compute_histogram: Histogram | None = None
        if meter_provider is not None:
            meter = meter_provider.get_meter("calculator.backend")
            if self._calculations_counter is None:
                self._calculations_counter = meter.create_counter(
                    "calculator.backend.calculations",
                    unit="1",
                )
            self._compute_histogram = meter.create_histogram(
                "calculator.backend.compute.duration",
                unit="ms",
            )

    @classmethod
    def from_settings(
        cls,
        settings: BackendSettings,
        repository: CalculationRepositoryProtocol,
        publisher: ResultStreamPublisherProtocol,
        tracer: Tracer,
        tasks: set[asyncio.Task[None]],
        *,
        meter_provider: MeterProvider | None = None,
        calculations_counter: Counter | None = None,
        logger: logging.Logger | None = None,
        calc_client: CalculationClientProtocol | None = None,
        token_exchanger: TokenExchangerProtocol | None = None,
    ) -> "CalculationWorker":
        """Erzeugt den Worker aus Laufzeitkonfiguration und gebundenen Diensten.

        Args:
            settings: Laufzeitkonfiguration mit den Worker-Grenzen.
            repository: Persistenz-Schnittstelle für Berechnungen.
            publisher: MQ-Schnittstelle für Ergebnis- und Fehlermeldungen.
            tracer: Tracer für den ``calculator.dispatch``-Span.
            tasks: Gemeinsame Menge laufender Hintergrund-Tasks.
            meter_provider: Optionaler MeterProvider für Custom-Metriken.
            calculations_counter: Optionaler, bereits registrierter Zähler.
            logger: Optionaler Logger; sonst der Modul-Logger.
            calc_client: Optionaler Client für den Dispatch an die calcops-Services.
            token_exchanger: Optionaler Tausch-Client für das calcops-Token.

        Returns:
            Der konfigurierte Berechnungs-Worker.
        """
        return cls(
            repository,
            publisher,
            tracer,
            tasks,
            max_concurrency=settings.worker_max_concurrency,
            max_pending=settings.worker_max_pending,
            meter_provider=meter_provider,
            calculations_counter=calculations_counter,
            logger=logger,
            calc_client=calc_client,
            token_exchanger=token_exchanger,
        )

    def schedule(
        self,
        cmd: SubmitCalculationCommand,
        subject_token: str | None = None,
    ) -> None:
        """Startet die Berechnung und überträgt den aktuellen OTel-Kontext.

        Args:
            cmd: Bereits synchron validierter Berechnungsauftrag.
            subject_token: Optionales geprüftes Bearer-Token des Aufrufers, das
                vor dem calcops-Aufruf getauscht wird.

        Raises:
            WorkerOverloadedError: Wenn die In-Flight-Warteschlange voll ist.
        """
        if len(self._tasks) >= self._max_pending:
            raise WorkerOverloadedError(
                "Der Berechnungsdienst ist ausgelastet; bitte später erneut versuchen."
            )
        context = otel_context.get_current()
        task: asyncio.Task[None] = asyncio.create_task(self._run(cmd, context, subject_token))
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
            self._logger.error(
                "Hintergrund-Task des Berechnungs-Workers ist unerwartet gescheitert.",
                exc_info=exception,
            )

    async def drain(self) -> None:
        """Wartet alle aktuell laufenden Hintergrund-Tasks ab."""
        tasks = list(self._tasks)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(
        self,
        cmd: SubmitCalculationCommand,
        context: Context,
        subject_token: str | None,
    ) -> None:
        """Berechnet, persistiert und veröffentlicht einen Auftrag.

        Args:
            cmd: Validierter Berechnungsauftrag.
            context: Beim Scheduling erfasster OTel-Kontext.
            subject_token: Optionales geprüftes Bearer-Token des Aufrufers.
        """
        token = otel_context.attach(context)
        started = time.perf_counter()
        succeeded = False
        try:
            with self._tracer.start_as_current_span(_DISPATCH_SPAN_NAME) as span:
                span.set_attribute("calculation.id", str(cmd.calculation_id))
                span.set_attribute("calculation.operator", cmd.operator)
                span.set_attribute("calculation.service", _SERVICE_BY_OPERATOR[cmd.operator])
                async with self._semaphore:
                    succeeded = await self._execute(span, cmd, subject_token)
        finally:
            duration_ms = (time.perf_counter() - started) * 1000
            if self._compute_histogram is not None:
                self._compute_histogram.record(duration_ms, {"operator": cmd.operator})
            if self._calculations_counter is not None:
                self._calculations_counter.add(
                    1,
                    {
                        "operator": cmd.operator,
                        "status": "ok" if succeeded else "error",
                    },
                )
            otel_context.detach(token)

    async def _execute(
        self,
        span: Span,
        cmd: SubmitCalculationCommand,
        subject_token: str | None,
    ) -> bool:
        """Dispatcht, persistiert und veröffentlicht einen Auftrag seriell begrenzt.

        Args:
            span: Aktiver ``calculator.dispatch``-Span.
            cmd: Validierter Berechnungsauftrag.
            subject_token: Optionales geprüftes Bearer-Token des Aufrufers.

        Returns:
            ``True`` bei erfolgreichem Dispatch, Persistenz und Veröffentlichung.
        """
        calc_client = self._calc_client
        try:
            if calc_client is None:
                raise RuntimeError("Kein Berechnungs-Client konfiguriert.")
            bearer_token: str | None = None
            if subject_token is not None and self._token_exchanger is not None:
                bearer_token = await self._token_exchanger.exchange(subject_token)
            if bearer_token is None:
                result = await calc_client.compute(
                    cmd.operator,
                    format_decimal_fixed(cmd.operand_a),
                    format_decimal_fixed(cmd.operand_b),
                )
            else:
                authenticated_client = cast(BearerCalculationClientProtocol, calc_client)
                result = await authenticated_client.compute(
                    cmd.operator,
                    format_decimal_fixed(cmd.operand_a),
                    format_decimal_fixed(cmd.operand_b),
                    bearer_token=bearer_token,
                )
            result_decimal = Decimal(result)
        except Exception as exc:
            await self._fail(span, exc, cmd, "Berechnung fehlgeschlagen.")
            return False

        try:
            created_at = await self._repository.insert_calculation(cmd, result_decimal)
        except Exception as exc:
            await self._fail(
                span,
                exc,
                cmd,
                "Berechnung konnte nicht persistiert werden.",
            )
            return False

        try:
            record = CalculationRecord(
                calculation_id=cmd.calculation_id,
                operand_a=format_decimal_fixed(cmd.operand_a),
                operator=cmd.operator,
                operand_b=format_decimal_fixed(cmd.operand_b),
                result=result,
                created_at=format_utc_timestamp(created_at),
            )
        except Exception as exc:
            await self._fail(
                span,
                exc,
                cmd,
                "Berechnungsergebnis konnte nicht formatiert werden.",
            )
            return False

        try:
            await self._publisher.publish_success(record, current_traceparent())
        except Exception:
            self._logger.exception(
                "Berechnungsergebnis konnte nicht im Redis-Stream veröffentlicht werden."
            )
            return False
        self._logger.info(
            "Berechnung persistiert und veröffentlicht: operator=%s calculation_id=%s result=%s",
            cmd.operator,
            cmd.calculation_id,
            record.result,
        )
        return True

    async def _fail(
        self,
        span: Span,
        exc: Exception,
        cmd: SubmitCalculationCommand,
        message: str,
    ) -> None:
        """Protokolliert einen Worker-Fehler und veröffentlicht die Fehlermeldung.

        Args:
            span: Aktiver ``calculator.dispatch``-Span.
            exc: Ursprüngliche Ausnahme.
            cmd: Betroffener Berechnungsauftrag.
            message: Deutschsprachige Log-Beschreibung.
        """
        span.record_exception(exc)
        span.set_status(Status(StatusCode.ERROR, message))
        self._logger.error(message, exc_info=exc)
        try:
            await self._publisher.publish_error(
                cmd.calculation_id,
                _ERROR_DETAIL,
                current_traceparent(),
            )
        except Exception:
            self._logger.exception(
                "Fehlermeldung konnte nicht im Redis-Stream veröffentlicht werden."
            )
