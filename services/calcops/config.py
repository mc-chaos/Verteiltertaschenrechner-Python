#!/usr/bin/env python3
# Linting: ruff check services/calcops/config.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Prozesskonfiguration der calcops-Microservices.

Ein calcops-Service rechnet genau einen Operator. Dieser und weitere
Betriebsparameter werden beim Start aus der Umgebung gelesen.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from services.shared.decimal_math import Operator

SERVICE_NAMES: Final[dict[Operator, str]] = {
    "+": "calc-add",
    "-": "calc-sub",
    "*": "calc-mul",
    "/": "calc-div",
}

DEFAULT_OTEL_SERVICE_NAMES: Final[dict[Operator, str]] = {
    "+": "calculator-add",
    "-": "calculator-sub",
    "*": "calculator-mul",
    "/": "calculator-div",
}

DEFAULT_PORT: Final[int] = 8002


@dataclass(frozen=True)
class CalcopsSettings:
    """Unveränderliche Konfiguration eines calcops-Service.

    Attributes:
        operator: Der fest im Prozess verankerte Operator.
        port: Der HTTP-Port, auf dem der Service lauscht.
        service_name: Der OpenTelemetry-Dienstname des Service.
    """

    operator: Operator
    port: int
    service_name: str

    @classmethod
    def from_env(cls) -> CalcopsSettings:
        """Liest die Konfiguration aus den Prozess-Umgebungsvariablen.

        Args:
            cls: Die aufzurufende Klasse.

        Returns:
            Eine ``CalcopsSettings``-Instanz aus den Umgebungsvariablen.

        Raises:
            ValueError: Wenn ``CALC_OPERATOR`` fehlt oder nicht genau einer
                der Werte ``+``, ``-``, ``*`` oder ``/`` ist. Die Meldung
                lautet dann exakt
                ``CALC_OPERATOR muss genau einer der Werte +, -, * oder / sein.``

        Gelesene Variablen:
            ``CALC_OPERATOR`` (Pflicht), ``CALC_PORT`` (Standard ``8002``)
            und ``OTEL_SERVICE_NAME`` (Standard je Operator aus
            ``DEFAULT_OTEL_SERVICE_NAMES``).

        Beispiel:
            >>> CalcopsSettings.from_env()
            Traceback (most recent call last):
            ...
            NotImplementedError: TASK-54: noch nicht implementiert
        """
        raise NotImplementedError("TASK-54: noch nicht implementiert")
