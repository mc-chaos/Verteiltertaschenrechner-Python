#!/usr/bin/env python3
# Linting: ruff check services/backend/config.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Prozesskonfiguration des Backend-Dispatchs.

Das Backend berechnet Ergebnisse nicht mehr selbst, sondern leitet sie an die
calcops-Microservices weiter. Dieses Modul bündelt die Endpunkt-URLs der vier
Services und die Retry-Konfiguration des HTTP-Clients.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from services.shared.decimal_math import Operator

DEFAULT_ENDPOINTS: Final[dict[Operator, str]] = {
    "+": "http://calc-add:8002/compute",
    "-": "http://calc-sub:8002/compute",
    "*": "http://calc-mul:8002/compute",
    "/": "http://calc-div:8002/compute",
}

DEFAULT_MAX_ATTEMPTS: Final[int] = 3


@dataclass(frozen=True)
class CalcDispatchSettings:
    """Unveränderliche Dispatch-Konfiguration des Backends.

    Attributes:
        endpoints: Mapping von Operator auf die Endpunkt-URL des zugehörigen
            calcops-Service.
        max_attempts: Höchstzahl der Versuche pro Berechnung (``1`` bis ``3``).

    Beispiel:
        >>> CalcDispatchSettings(
        ...     endpoints={"+": "http://calc-add:8002/compute"},
        ...     max_attempts=3,
        ... )
        CalcDispatchSettings(endpoints={'+': 'http://calc-add:8002/compute'}, max_attempts=3)
    """

    endpoints: Mapping[Operator, str]
    max_attempts: int

    @classmethod
    def from_env(cls) -> CalcDispatchSettings:
        """Liest die Dispatch-Konfiguration aus den Umgebungsvariablen.

        Gelesen werden ``CALC_SERVICE_ADD_URL``, ``CALC_SERVICE_SUB_URL``,
        ``CALC_SERVICE_MUL_URL`` und ``CALC_SERVICE_DIV_URL``. Fehlt eine
        Variable, gilt der jeweilige Standardwert aus ``DEFAULT_ENDPOINTS``.
        Zusätzlich wird ``CALC_CLIENT_MAX_ATTEMPTS`` gelesen: erlaubt ist eine
        Ganzzahl von ``1`` bis ``3``, fehlt die Variable, gilt ``3``. Ein
        nicht ganzzahliger, leerer oder außerhalb des Bereichs liegender Wert
        löst einen ``ValueError`` mit der Meldung
        ``CALC_CLIENT_MAX_ATTEMPTS muss eine Ganzzahl von 1 bis 3 sein.`` aus.

        Returns:
            Eine ``CalcDispatchSettings``-Instanz aus den Umgebungsvariablen.

        Raises:
            ValueError: Wenn ``CALC_CLIENT_MAX_ATTEMPTS`` nicht ganzzahlig,
                leer oder außerhalb des Bereichs ``1`` bis ``3`` liegt.

        Beispiel:
            >>> settings = CalcDispatchSettings.from_env()
            >>> settings.max_attempts
            3
        """
        raise NotImplementedError("TASK-55: noch nicht implementiert")
