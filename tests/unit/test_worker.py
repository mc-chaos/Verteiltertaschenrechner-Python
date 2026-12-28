#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_worker.py
# Testing: pytest tests/unit/test_worker.py
# Frameworks: ruff, pytest, opentelemetry

"""Unit-Tests für den CalculationWorker (TASK-58).

Geprüft werden die Reihenfolge Dispatch → DB-Insert → MQ-Publish, die
Fehlerabbildung (INTERNAL_ERROR/"Berechnung fehlgeschlagen"), Teilfehler nach
dem Insert, die Lastgrenzen (Semaphore und Pending-Limit) sowie die
OTel-Kontextübertragung und die Backend-Metriken. Alle externen Abhängigkeiten
laufen über benannte Fake-Klassen.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final, cast
from uuid import UUID

import pytest
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    Histogram,
    HistogramDataPoint,
    InMemoryMetricReader,
    Metric,
    NumberDataPoint,
    Sum,
)
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from services.backend.calc_client import CalculationUnavailableError
from services.backend.worker import CalculationWorker, WorkerOverloadedError
from services.shared.decimal_math import Operator
from services.shared.models import CalculationRecord, SubmitCalculationCommand

UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
CREATED_AT: Final[datetime] = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
FEHLER_DETAIL: Final[str] = "Berechnung fehlgeschlagen"
TRACEPARENT_MUSTER: Final[re.Pattern[str]] = re.compile(
    r"[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}"
)
COUNTER_NAME: Final[str] = "calculator.backend.calculations"
HISTOGRAMM_NAME: Final[str] = "calculator.backend.compute.duration"


class FakeCalculationClient:
    """Benannte Client-Attrappe: protokolliert Aufrufe, wartet und wirft optional.

    ``blockade`` hält jeden Aufruf fest, bis das Event gesetzt wird; damit
    lassen sich Gleichzeitigkeit und Pending-Limit deterministisch prüfen.
    """

    def __init__(
        self,
        ergebnis: str = "16.5",
        fehler: Exception | None = None,
        verzoegerung: float = 0.0,
        ereignisse: list[str] | None = None,
        blockade: asyncio.Event | None = None,
    ) -> None:
        """Initialisiert die Attrappe mit Ergebnis, Fehler, Delay und Blockade."""
        self.ergebnis = ergebnis
        self.fehler = fehler
        self.verzoegerung = verzoegerung
        self.ereignisse = ereignisse if ereignisse is not None else []
        self.blockade = blockade
        self.aufrufe: list[tuple[Operator, str, str]] = []
        self.aktive = 0
        self.max_aktive = 0

    async def compute(self, operator: Operator, operand_a: str, operand_b: str) -> str:
        """Protokolliert den Aufruf und liefert Ergebnis oder Fehler."""
        self.aufrufe.append((operator, operand_a, operand_b))
        self.ereignisse.append("compute")
        self.aktive += 1
        self.max_aktive = max(self.max_aktive, self.aktive)
        try:
            if self.verzoegerung > 0:
                await asyncio.sleep(self.verzoegerung)
            if self.blockade is not None:
                await self.blockade.wait()
            if self.fehler is not None:
                raise self.fehler
            return self.ergebnis
        finally:
            self.aktive -= 1


class FakeRepository:
    """Benannte Repository-Attrappe: protokolliert Inserts und liefert created_at."""

    def __init__(
        self,
        created_at: datetime = CREATED_AT,
        fehler: Exception | None = None,
        ereignisse: list[str] | None = None,
    ) -> None:
        """Initialisiert die Attrappe mit Zeitstempel und optionalem Fehler."""
        self.created_at = created_at
        self.fehler = fehler
        self.ereignisse = ereignisse if ereignisse is not None else []
        self.aufrufe: list[tuple[SubmitCalculationCommand, Decimal, str, str]] = []

    async def insert_calculation(
        self,
        command: SubmitCalculationCommand,
        result: Decimal,
        owner_sub: str,
        owner_name: str,
    ) -> datetime:
        """Protokolliert den Insert und liefert den konfigurierten Zeitstempel."""
        self.aufrufe.append((command, result, owner_sub, owner_name))
        self.ereignisse.append("insert")
        if self.fehler is not None:
            raise self.fehler
        return self.created_at


class FakePublisher:
    """Benannte Publisher-Attrappe: protokolliert Erfolgs- und Fehler-Publishes."""

    def __init__(
        self,
        erfolg_fehler: Exception | None = None,
        ereignisse: list[str] | None = None,
    ) -> None:
        """Initialisiert die Attrappe mit optionalem Fehler im Erfolgs-Publish."""
        self.erfolg_fehler = erfolg_fehler
        self.ereignisse = ereignisse if ereignisse is not None else []
        self.erfolge: list[tuple[CalculationRecord, str]] = []
        self.fehler_aufrufe: list[tuple[UUID, str, str]] = []

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Protokolliert den Erfolgs-Publish und wirft optional."""
        self.erfolge.append((record, traceparent))
        self.ereignisse.append("publish_success")
        if self.erfolg_fehler is not None:
            raise self.erfolg_fehler

    async def publish_error(self, calculation_id: UUID, detail: str, traceparent: str) -> None:
        """Protokolliert den Fehler-Publish."""
        self.fehler_aufrufe.append((calculation_id, detail, traceparent))
        self.ereignisse.append("publish_error")


class ProtokollHandler(logging.Handler):
    """Benannter Log-Handler: sammelt LogRecords für die Teilfehler-Prüfung."""

    def __init__(self) -> None:
        """Initialisiert den Handler mit leerem Protokoll."""
        super().__init__()
        self.eintraege: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Sammelt den LogRecord."""
        self.eintraege.append(record)


def _baue_command(
    operand_a: str = "12.5",
    operator: Operator = "+",
    operand_b: str = "4",
    calculation_id: str = UUID_BEISPIEL,
) -> SubmitCalculationCommand:
    """Konstruiert einen validierten Auftrag mit fester UUID."""
    felder: dict[str, str] = {
        "calculation_id": calculation_id,
        "operand_a": operand_a,
        "operator": operator,
        "operand_b": operand_b,
    }
    # Bewusst untypisierte Übergabe: Das Modell validiert die Strings zur Laufzeit.
    return SubmitCalculationCommand(**cast("dict[str, Any]", felder))


def _gueltiger_traceparent(traceparent: str) -> bool:
    """Prüft, ob der traceparent leer oder ein gültiger W3C-String ist."""
    return traceparent == "" or TRACEPARENT_MUSTER.fullmatch(traceparent) is not None


def _metriken(reader: InMemoryMetricReader, name: str) -> list[Metric]:
    """Sammelt Metriken eines Namens; ohne Messdaten wird [] geliefert."""
    daten = reader.get_metrics_data()
    if daten is None:
        return []
    return [
        metrik
        for resource in daten.resource_metrics
        for scope in resource.scope_metrics
        for metrik in scope.metrics
        if metrik.name == name
    ]


def _datenpunkte(
    reader: InMemoryMetricReader, name: str
) -> list[NumberDataPoint | HistogramDataPoint]:
    """Sammelt Datenpunkte einer Metrik aus Summen und Histogrammen."""
    punkte: list[NumberDataPoint | HistogramDataPoint] = []
    for metrik in _metriken(reader, name):
        if isinstance(metrik.data, Sum | Histogram):
            punkte.extend(metrik.data.data_points)
    return punkte


async def test_erfolg_reihenfolge_und_datendurchfluss() -> None:
    """Erfolg: compute → insert → publish_success mit formatierten Operanden."""
    ereignisse: list[str] = []
    client = FakeCalculationClient(ergebnis="5.50", ereignisse=ereignisse)
    repository = FakeRepository(ereignisse=ereignisse)
    publisher = FakePublisher(ereignisse=ereignisse)
    worker = CalculationWorker(repository=repository, publisher=publisher, calc_client=client)
    command = _baue_command(operand_a="1.50", operand_b="4.00")
    worker.schedule(command, "u1", "Alice")
    await worker.drain()
    assert ereignisse == ["compute", "insert", "publish_success"]
    assert client.aufrufe == [("+", "1.5", "4")]
    assert repository.aufrufe == [(command, Decimal("5.50"), "u1", "Alice")]
    assert len(publisher.erfolge) == 1
    record, traceparent = publisher.erfolge[0]
    assert record.calculation_id == command.calculation_id
    assert record.operand_a == "1.5"
    assert record.operand_b == "4"
    assert record.operator == "+"
    assert record.result == "5.50"
    assert record.created_at == CREATED_AT
    assert _gueltiger_traceparent(traceparent)
    assert publisher.fehler_aufrufe == []


async def test_client_fehler_veroeffentlicht_fehler_ohne_insert() -> None:
    """CalculationUnavailableError: publish_error, kein Insert, kein Erfolg."""
    ereignisse: list[str] = []
    client = FakeCalculationClient(
        fehler=CalculationUnavailableError("Keine Berechnung über calcops-Services möglich."),
        ereignisse=ereignisse,
    )
    repository = FakeRepository(ereignisse=ereignisse)
    publisher = FakePublisher(ereignisse=ereignisse)
    worker = CalculationWorker(repository=repository, publisher=publisher, calc_client=client)
    command = _baue_command()
    worker.schedule(command, "u1", "Alice")
    await worker.drain()
    assert ereignisse == ["compute", "publish_error"]
    assert repository.aufrufe == []
    assert publisher.erfolge == []
    assert len(publisher.fehler_aufrufe) == 1
    calculation_id, detail, traceparent = publisher.fehler_aufrufe[0]
    assert calculation_id == command.calculation_id
    assert detail == FEHLER_DETAIL
    assert _gueltiger_traceparent(traceparent)


async def test_ungueltiges_ergebnis_loest_fehlerpfad_aus() -> None:
    """Ein nicht dezimaler Ergebnis-String führt zum Fehlerpfad ohne Insert."""
    ereignisse: list[str] = []
    client = FakeCalculationClient(ergebnis="abc", ereignisse=ereignisse)
    repository = FakeRepository(ereignisse=ereignisse)
    publisher = FakePublisher(ereignisse=ereignisse)
    worker = CalculationWorker(repository=repository, publisher=publisher, calc_client=client)
    command = _baue_command()
    worker.schedule(command, "u1", "Alice")
    await worker.drain()
    assert repository.aufrufe == []
    assert publisher.erfolge == []
    assert len(publisher.fehler_aufrufe) == 1
    calculation_id, detail, _ = publisher.fehler_aufrufe[0]
    assert calculation_id == command.calculation_id
    assert detail == FEHLER_DETAIL


async def test_db_fehler_veroeffentlicht_fehler_ohne_erfolg() -> None:
    """Insert-Fehler: publish_error mit Fehlerdetail, kein Erfolgs-Publish."""
    ereignisse: list[str] = []
    client = FakeCalculationClient(ereignisse=ereignisse)
    repository = FakeRepository(
        fehler=RuntimeError("Die Datenbank ist nicht erreichbar."), ereignisse=ereignisse
    )
    publisher = FakePublisher(ereignisse=ereignisse)
    worker = CalculationWorker(repository=repository, publisher=publisher, calc_client=client)
    command = _baue_command()
    worker.schedule(command, "u1", "Alice")
    await worker.drain()
    assert ereignisse == ["compute", "insert", "publish_error"]
    assert publisher.erfolge == []
    assert len(publisher.fehler_aufrufe) == 1
    calculation_id, detail, _ = publisher.fehler_aufrufe[0]
    assert calculation_id == command.calculation_id
    assert detail == FEHLER_DETAIL


async def test_publish_fehler_nach_insert_wird_abgefangen() -> None:
    """Teilfehler: Publish-Fehler nach Insert wird geloggt, kein publish_error."""
    handler = ProtokollHandler()
    logger = logging.getLogger("task58.worker.teilfehler")
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    client = FakeCalculationClient()
    repository = FakeRepository()
    publisher = FakePublisher(erfolg_fehler=ConnectionError("Redis nicht erreichbar"))
    worker = CalculationWorker(
        repository=repository, publisher=publisher, calc_client=client, logger=logger
    )
    try:
        worker.schedule(_baue_command(), "u1", "Alice")
        await worker.drain()
        assert len(repository.aufrufe) == 1
        assert publisher.fehler_aufrufe == []
        assert handler.eintraege != []
    finally:
        logger.removeHandler(handler)


async def test_max_concurrency_begrenzt_gleichzeitige_berechnungen() -> None:
    """max_concurrency=2: vier blockierte Aufträge laufen mit höchstens zwei aktiv."""
    blockade = asyncio.Event()
    client = FakeCalculationClient(blockade=blockade)
    worker = CalculationWorker(
        repository=FakeRepository(),
        publisher=FakePublisher(),
        calc_client=client,
        max_concurrency=2,
    )
    for index in range(4):
        worker.schedule(
            _baue_command(calculation_id=f"123e4567-e89b-12d3-a456-42661417400{index}"),
            "u1",
            "Alice",
        )
    await asyncio.sleep(0.02)
    assert client.max_aktive <= 2
    blockade.set()
    await worker.drain()
    assert len(client.aufrufe) == 4
    assert client.max_aktive <= 2


async def test_max_pending_lehnt_zweiten_auftrag_ab() -> None:
    """max_pending=1: zweiter Auftrag wirft WorkerOverloadedError, nach drain wieder frei."""
    blockade = asyncio.Event()
    client = FakeCalculationClient(blockade=blockade)
    worker = CalculationWorker(
        repository=FakeRepository(),
        publisher=FakePublisher(),
        calc_client=client,
        max_pending=1,
    )
    worker.schedule(_baue_command(), "u1", "Alice")
    with pytest.raises(WorkerOverloadedError) as excinfo:
        worker.schedule(
            _baue_command(calculation_id="123e4567-e89b-12d3-a456-426614174001"), "u1", "Alice"
        )
    # Der Wortlaut ist nicht verbatim fixiert; die Meldung muss die Überlast
    # auf Deutsch benennen (Specifier: "deutsche Meldung").
    meldung = str(excinfo.value)
    assert meldung != ""
    assert any(
        wort in meldung
        for wort in ("überlastet", "ausgelastet", "erschöpft", "voll", "Warteschlange", "Pending")
    )
    blockade.set()
    await worker.drain()
    worker.schedule(
        _baue_command(calculation_id="123e4567-e89b-12d3-a456-426614174002"), "u1", "Alice"
    )
    await worker.drain()
    assert len(client.aufrufe) == 2


@pytest.mark.parametrize(
    ("operator", "service"),
    [("+", "calc-add"), ("-", "calc-sub"), ("*", "calc-mul"), ("/", "calc-div")],
)
async def test_dispatch_span_uebernimmt_otel_kontext(operator: Operator, service: str) -> None:
    """calculator.dispatch erbt die Trace-ID des aktiven Parent-Spans und trägt Attribute."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    try:
        tracer = provider.get_tracer("task58-test")
        worker = CalculationWorker(
            repository=FakeRepository(),
            publisher=FakePublisher(),
            calc_client=FakeCalculationClient(),
            tracer=tracer,
        )
        command = _baue_command(operator=operator)
        with tracer.start_as_current_span("eltern") as eltern:
            worker.schedule(command, "u1", "Alice")
            await worker.drain()
        spans = [
            span for span in exporter.get_finished_spans() if span.name == "calculator.dispatch"
        ]
        assert len(spans) == 1
        span = spans[0]
        context = span.context
        assert context is not None
        assert context.trace_id == eltern.get_span_context().trace_id
        assert span.parent is not None
        assert span.parent.span_id == eltern.get_span_context().span_id
        attribute = span.attributes
        assert attribute is not None
        assert attribute["calculation.id"] == str(command.calculation_id)
        assert attribute["calculation.operator"] == operator
        assert attribute["calculation.service"] == service
    finally:
        provider.shutdown()


async def test_counter_und_histogramm_bei_erfolg() -> None:
    """Erfolg zählt status=ok; das Histogramm misst die Dispatch-Dauer in ms."""
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    try:
        meter = provider.get_meter("task58-test")
        counter = meter.create_counter(COUNTER_NAME, unit="1")
        histogramm = meter.create_histogram(HISTOGRAMM_NAME, unit="ms")
        worker = CalculationWorker(
            repository=FakeRepository(),
            publisher=FakePublisher(),
            calc_client=FakeCalculationClient(verzoegerung=0.02),
            calculations_counter=counter,
            compute_duration=histogramm,
        )
        worker.schedule(_baue_command(), "u1", "Alice")
        await worker.drain()
        zaehler_punkte = _datenpunkte(reader, COUNTER_NAME)
        assert len(zaehler_punkte) == 1
        zaehler = zaehler_punkte[0]
        assert isinstance(zaehler, NumberDataPoint)
        assert zaehler.attributes == {"operator": "+", "status": "ok"}
        assert zaehler.value == 1
        metriken = _metriken(reader, HISTOGRAMM_NAME)
        assert len(metriken) == 1
        assert metriken[0].unit == "ms"
        dauer_punkte = _datenpunkte(reader, HISTOGRAMM_NAME)
        assert len(dauer_punkte) == 1
        dauer = dauer_punkte[0]
        assert isinstance(dauer, HistogramDataPoint)
        assert dauer.attributes == {"operator": "+"}
        assert dauer.count >= 1
        assert dauer.sum is not None
        assert dauer.sum >= 15.0
    finally:
        provider.shutdown()


async def test_counter_und_histogramm_bei_fehler() -> None:
    """Fehler zählt status=error; die Dauer wird auch im Fehlerfall gemessen."""
    reader = InMemoryMetricReader()
    provider = MeterProvider(metric_readers=[reader])
    try:
        meter = provider.get_meter("task58-test")
        counter = meter.create_counter(COUNTER_NAME, unit="1")
        histogramm = meter.create_histogram(HISTOGRAMM_NAME, unit="ms")
        worker = CalculationWorker(
            repository=FakeRepository(),
            publisher=FakePublisher(),
            calc_client=FakeCalculationClient(
                fehler=CalculationUnavailableError("Keine Berechnung möglich.")
            ),
            calculations_counter=counter,
            compute_duration=histogramm,
        )
        worker.schedule(_baue_command(operator="-"), "u1", "Alice")
        await worker.drain()
        zaehler_punkte = _datenpunkte(reader, COUNTER_NAME)
        assert len(zaehler_punkte) == 1
        zaehler = zaehler_punkte[0]
        assert isinstance(zaehler, NumberDataPoint)
        assert zaehler.attributes == {"operator": "-", "status": "error"}
        assert zaehler.value == 1
        dauer_punkte = _datenpunkte(reader, HISTOGRAMM_NAME)
        assert len(dauer_punkte) == 1
        dauer = dauer_punkte[0]
        assert isinstance(dauer, HistogramDataPoint)
        assert dauer.attributes == {"operator": "-"}
        assert dauer.count >= 1
    finally:
        provider.shutdown()
