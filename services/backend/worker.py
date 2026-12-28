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

import logging
from typing import Protocol

from opentelemetry.metrics import Counter, Histogram
from opentelemetry.trace import Tracer

from services.backend.calc_client import CalculationClientProtocol
from services.backend.mq_publisher import ResultStreamPublisherProtocol
from services.backend.repository import CalculationRepositoryProtocol
from services.shared.models import SubmitCalculationCommand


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
        self._tracer = tracer
        self._max_concurrency = max_concurrency
        self._max_pending = max_pending
        self._calculations_counter = calculations_counter
        self._compute_duration = compute_duration
        self._logger = logger

    def schedule(self, command: SubmitCalculationCommand, owner_sub: str, owner_name: str) -> None:
        """Plant einen validierten Auftrag zur asynchronen Abarbeitung ein.

        Überschreitet die Zahl der wartenden Aufträge ``max_pending``, wird
        ``WorkerOverloadedError`` mit einer deutschen Meldung ausgelöst. Der
        aktive OTel-Kontext wird mit ``opentelemetry.context.get_current``
        erfasst und im Task per ``attach``/``detach`` wiederhergestellt. Der
        Task läuft unter einer ``asyncio.Semaphore`` (``max_concurrency``) und
        dispatcht über ``calc_client.compute``, persistiert per
        ``repository.insert_calculation`` und veröffentlicht den Erfolg über
        ``publisher.publish_success``.

        Args:
            command: Der validierte Berechnungsauftrag.
            owner_sub: Die stabile Identität des Eigentümers.
            owner_name: Der Anzeigename des Eigentümers.

        Raises:
            WorkerOverloadedError: Wenn das Pending-Limit erschöpft ist.
            NotImplementedError: Solange TASK-58 den Ablauf nicht umsetzt.
        """
        raise NotImplementedError("TASK-58: noch nicht implementiert")

    async def drain(self) -> None:
        """Wartet, bis alle eingeplanten Tasks abgeschlossen sind.

        Raises:
            NotImplementedError: Solange TASK-58 den Ablauf nicht umsetzt.
        """
        raise NotImplementedError("TASK-58: noch nicht implementiert")
