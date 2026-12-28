#!/usr/bin/env python3
# Linting: ruff check services/frontend/grpc_client.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, grpcio

"""gRPC-Client des Frontend-BFF zum Backend-``CalculatorService``.

Das Modul kapselt den ``SubmitCalculation``-Aufruf gegen den Backend-gRPC-Server
sowie die Abbildung der gRPC-Fehler auf die Browser-Fehler des Frontends. Die
Fehlerklassen sind die stabile Schnittstelle für die Fehlerabbildung in der
Berechnungs-API; die Implementierung des Clients folgt in der Umsetzungsphase.
"""

from __future__ import annotations

from typing import Protocol


class BackendGrpcValidationError(Exception):
    """gRPC-Status ``INVALID_ARGUMENT``: ungültige Eingabe → ``HTTP 422``.

    Die Detailmeldung stammt aus dem Backend (z. B. ungültiger Operand oder
    Division durch null).
    """


class BackendGrpcProtocolError(Exception):
    """Protokoll-, Transport- oder ID-Fehler des gRPC-Aufrufs → ``HTTP 502``.

    Umfasst ``INTERNAL``, Transportfehler, unerwartete Antwortformate sowie eine
    von der Anfrage abweichende ``calculation_id`` in der Antwort.
    """


class BackendGrpcUnavailableError(Exception):
    """gRPC-Status ``UNAVAILABLE`` (z. B. Überlast) → ``HTTP 503`` mit ``Retry-After``.

    Attributes:
        retry_after_seconds: Die aus der ``RetryInfo`` des Backends abgeleitete
            Wartezeit (aufgerundet, mindestens ``1`` s).
    """

    def __init__(self, retry_after_seconds: int) -> None:
        """Initialisiert den Fehler mit der Wartezeit.

        Args:
            retry_after_seconds: Die aufgerundete Wartezeit in Sekunden.
        """
        super().__init__(f"Backend nicht erreichbar; Retry-After {retry_after_seconds} s.")
        self.retry_after_seconds = retry_after_seconds


class BackendGrpcTimeoutError(BackendGrpcUnavailableError):
    """gRPC-Status ``DEADLINE_EXCEEDED`` → ``HTTP 503`` mit ``Retry-After``."""


class BackendGrpcClientProtocol(Protocol):
    """Vertrag für den gRPC-Aufruf ``CalculatorService.SubmitCalculation``."""

    async def submit(
        self,
        *,
        calculation_id: str,
        operand_a: str,
        operator: str,
        operand_b: str,
        authorization: str,
    ) -> None:
        """Übergibt einen Berechnungsauftrag an das Backend.

        Args:
            calculation_id: Die vom Frontend vergebene UUID des Auftrags.
            operand_a: Erster Operand als String.
            operator: Der Operator als String (``+``, ``-``, ``*`` oder ``/``).
            operand_b: Zweiter Operand als String.
            authorization: Der ``authorization``-Wert (``Bearer <token>``) mit
                Audience ``backend``.

        Raises:
            BackendGrpcValidationError: Bei ``INVALID_ARGUMENT``.
            BackendGrpcUnavailableError: Bei ``UNAVAILABLE``.
            BackendGrpcTimeoutError: Bei ``DEADLINE_EXCEEDED``.
            BackendGrpcProtocolError: Bei ``INTERNAL``, Transport- oder
                Protokollfehlern.
        """
        ...


class BackendGrpcClient:
    """Produktiver gRPC-Client zum Backend (Implementierung folgt in TASK-61)."""

    def __init__(self, target: str, timeout_seconds: float) -> None:
        """Initialisiert den Client mit Zieladresse und Zeitlimit.

        Args:
            target: Das gRPC-Ziel im Format ``host:port``.
            timeout_seconds: Das Zeitlimit des Aufrufs in Sekunden.
        """
        self._target = target
        self._timeout_seconds = timeout_seconds

    async def submit(
        self,
        *,
        calculation_id: str,
        operand_a: str,
        operator: str,
        operand_b: str,
        authorization: str,
    ) -> None:
        """Übergibt einen Berechnungsauftrag an das Backend.

        Args:
            calculation_id: Die vom Frontend vergebene UUID des Auftrags.
            operand_a: Erster Operand als String.
            operator: Der Operator als String.
            operand_b: Zweiter Operand als String.
            authorization: Der ``authorization``-Wert (``Bearer <token>``).

        Raises:
            NotImplementedError: Bis zur Umsetzungsphase (TASK-61).
        """
        raise NotImplementedError("TASK-61: noch nicht implementiert")
