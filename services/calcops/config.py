#!/usr/bin/env python3
# Linting: ruff check services/calcops/config.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Prozesskonfiguration der calcops-Microservices.

Ein calcops-Service rechnet genau einen Operator. Dieser und weitere
Betriebsparameter werden beim Start aus der Umgebung gelesen.
"""

from __future__ import annotations

import os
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

_OPERATOR_ERROR = "CALC_OPERATOR muss genau einer der Werte +, -, * oder / sein."


def _parse_port(raw: str | None) -> int:
    """Parst ``CALC_PORT`` und prüft den Wertebereich.

    Args:
        raw: Der rohe Wert der Umgebungsvariable; ``None`` bedeutet Default.

    Returns:
        Der geprüfte Port.

    Raises:
        ValueError: Wenn der Wert keine Ganzzahl ist oder außerhalb von
            ``1`` bis ``65535`` liegt.
    """
    if raw is None:
        return DEFAULT_PORT
    try:
        port = int(raw)
    except ValueError as exc:
        raise ValueError("CALC_PORT muss eine Ganzzahl sein.") from exc
    if not 1 <= port <= 65535:
        raise ValueError("CALC_PORT muss im Bereich 1 bis 65535 liegen.")
    return port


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

        Gelesen werden ``CALC_OPERATOR`` (Pflicht), ``CALC_PORT`` (Standard
        ``8002``) und ``OTEL_SERVICE_NAME`` (Standard je Operator aus
        ``DEFAULT_OTEL_SERVICE_NAMES``).

        Returns:
            Eine ``CalcopsSettings``-Instanz aus den Umgebungsvariablen.

        Raises:
            ValueError: Wenn ``CALC_OPERATOR`` fehlt oder nicht genau einer
                der Werte ``+``, ``-``, ``*`` oder ``/`` ist, oder wenn
                ``CALC_PORT`` ungültig ist.
        """
        raw_operator = os.environ.get("CALC_OPERATOR")
        if raw_operator not in SERVICE_NAMES:
            raise ValueError(_OPERATOR_ERROR)
        operator: Operator = raw_operator
        port = _parse_port(os.environ.get("CALC_PORT"))
        service_name = os.environ.get("OTEL_SERVICE_NAME") or DEFAULT_OTEL_SERVICE_NAMES[operator]
        return cls(operator=operator, port=port, service_name=service_name)
