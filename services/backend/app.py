#!/usr/bin/env python3
# Linting: ruff check services/backend/app.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, grpcio

"""FastAPI-Anwendung und gRPC-Servicer des Backends.

Das Modul baut die Backend-Anwendung: einen gRPC-Server für
``CalculatorService.SubmitCalculation`` sowie einen HTTP-Health-Endpunkt
``GET /healthz``. Der gRPC-Auftrag wird validiert, authentifiziert und an den
Worker übergeben; die Antwort bestätigt die Annahme asynchron.
"""

from __future__ import annotations

import logging
from typing import Protocol

import grpc
import httpx
from fastapi import FastAPI
from opentelemetry.metrics import Counter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Tracer

from services.backend.auth import AuthValidatorProtocol
from services.backend.calc_client import CalculationClientProtocol
from services.backend.config import BackendSettings
from services.backend.mq_publisher import ResultStreamPublisherProtocol
from services.backend.repository import CalculationRepositoryProtocol
from services.backend.worker import CalculationWorkerProtocol
from services.shared.proto import calculator_pb2_grpc


class SubmitCalculationRequestMessage(Protocol):
    """Typschnittstelle der dynamisch gebauten ``SubmitCalculationRequest``-Klasse.

    Die protobuf-Klasse entsteht erst zur Laufzeit im generierten Modul und ist
    für pyright statisch nicht sichtbar (``calculator_pb2.py`` ist ausgenommen).
    Dieses Protokoll legt die Felder fest, die der Servicer aus dem Request
    liest.

    Attributes:
        calculation_id: Die UUID des Auftrags als String.
        operand_a: Erster Operand als String.
        operator: Der Operator als String.
        operand_b: Zweiter Operand als String.
    """

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str


class SubmitCalculationResponseMessage(Protocol):
    """Typschnittstelle der dynamisch gebauten ``SubmitCalculationResponse``-Klasse.

    Die protobuf-Klasse entsteht erst zur Laufzeit im generierten Modul und ist
    für pyright statisch nicht sichtbar. Dieses Protokoll legt die Felder fest,
    die der Servicer in die Antwort schreibt.

    Attributes:
        calculation_id: Die UUID des Auftrags als String.
        status: Der Status; bei Annahme ``accepted``.
    """

    calculation_id: str
    status: str


class BackendHealthProbe(Protocol):
    """Vertrag für die Zustandsprüfung der abhängigen Dienste."""

    async def check_database(self) -> bool:
        """Prüft, ob die PostgreSQL-Datenbank erreichbar ist.

        Returns:
            ``True``, wenn die Datenbank erreichbar ist, sonst ``False``.
        """
        ...

    async def check_mq(self) -> bool:
        """Prüft, ob der MQ (Redis) erreichbar ist.

        Returns:
            ``True``, wenn der MQ erreichbar ist, sonst ``False``.
        """
        ...


class CalculatorServicer(calculator_pb2_grpc.CalculatorServiceServicer):
    """gRPC-Servicer für ``CalculatorService.SubmitCalculation``.

    Validiert den Auftrag über ``SubmitCalculationCommand``, authentifiziert
    die Metadata ``authorization`` und übergibt den Auftrag an den Worker.

    Attributes:
        worker: Der Worker, an den validierte Aufträge übergeben werden.
        auth_validator: Validator für das ``authorization``-Metadata.
        tracer: Optionaler Tracer für den ``calculator.dispatch``-Span.
        logger: Optionaler Logger.
        calculations_counter: Optionaler Zähler
            ``calculator.backend.calculations``.

    Beispiel:
        >>> servicer = CalculatorServicer(worker=worker, auth_validator=validator)
    """

    def __init__(
        self,
        worker: CalculationWorkerProtocol,
        auth_validator: AuthValidatorProtocol,
        *,
        tracer: Tracer | None = None,
        logger: logging.Logger | None = None,
        calculations_counter: Counter | None = None,
    ) -> None:
        """Initialisiert den Servicer mit Worker und Authentifizierung.

        Args:
            worker: Der Worker, an den validierte Aufträge übergeben werden.
            auth_validator: Validator für das ``authorization``-Metadata.
            tracer: Optionaler Tracer für den ``calculator.dispatch``-Span.
            logger: Optionaler Logger.
            calculations_counter: Optionaler Zähler
                ``calculator.backend.calculations``.
        """
        self._worker = worker
        self._auth_validator = auth_validator
        self._tracer = tracer
        self._logger = logger
        self._calculations_counter = calculations_counter

    async def SubmitCalculation(  # noqa: N802
        self,
        request: SubmitCalculationRequestMessage,
        context: grpc.aio.ServicerContext[
            SubmitCalculationRequestMessage,
            SubmitCalculationResponseMessage,
        ],
    ) -> SubmitCalculationResponseMessage:
        """Nimmt einen Berechnungsauftrag entgegen und plant ihn ein.

        Der ``authorization``-Wert wird aus ``context.invocation_metadata()``
        gelesen (Schlüssel case-insensitiv, Bytes als latin-1) und über den
        Validator geprüft. Ungültige Aufträge führen zu ``INVALID_ARGUMENT``,
        fehlende Token zu ``UNAUTHENTICATED``, unzureichende Rollen zu
        ``PERMISSION_DENIED`` und Überlast zu ``UNAVAILABLE`` mit einer
        ``RetryInfo`` von fünf Sekunden.

        Args:
            request: Der eingehende gRPC-Request.
            context: Der gRPC-Servicer-Kontext.

        Returns:
            Die Antwort mit ``calculation_id`` und ``status="accepted"``.

        Raises:
            NotImplementedError: Solange TASK-58 den Ablauf nicht umsetzt.
        """
        raise NotImplementedError("TASK-58: noch nicht implementiert")


def create_backend_app(
    settings: BackendSettings | None = None,
    *,
    repository: CalculationRepositoryProtocol | None = None,
    publisher: ResultStreamPublisherProtocol | None = None,
    calc_client: CalculationClientProtocol | None = None,
    auth_validator: AuthValidatorProtocol | None = None,
    worker: CalculationWorkerProtocol | None = None,
    health_probe: BackendHealthProbe | None = None,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    http_client: httpx.AsyncClient | None = None,
    logger: logging.Logger | None = None,
) -> FastAPI:
    """Baut die FastAPI-App samt gRPC-Server und Health-Endpunkt.

    Die App stellt ``GET /healthz`` bereit, das Datenbank und MQ parallel
    prüft (``200`` bei beiden ``ok``, sonst ``503`` mit ``degraded``). Der
    Lifespan startet den ``grpc.aio.server()`` auf ``0.0.0.0:<grpc_port>``,
    registriert den Servicer und beendet ihn beim Shutdown nach ``drain()``.
    Fehlende Abhängigkeiten werden aus ``settings`` aufgebaut.

    Args:
        settings: Die Prozesskonfiguration; ohne Angabe aus der Umgebung.
        repository: Optional injiziertes Repository.
        publisher: Optional injizierter MQ-Publisher.
        calc_client: Optional injizierter calcops-Client.
        auth_validator: Optional injizierter Auth-Validator.
        worker: Optional injizierter Worker.
        health_probe: Optional injizierte Zustandsprüfung.
        tracer_provider: Optional injizierter ``TracerProvider``.
        meter_provider: Optional injizierter ``MeterProvider``.
        http_client: Optional injizierter ``httpx.AsyncClient``.
        logger: Optional injizierter Logger.

    Returns:
        Die konfigurierte ``FastAPI``-Anwendung.

    Raises:
        NotImplementedError: Solange TASK-58 die App nicht umsetzt.
    """
    raise NotImplementedError("TASK-58: noch nicht implementiert")
