#!/usr/bin/env python3
# Linting: ruff check services/calcops/config.py
# Testing: pytest tests/unit/test_calcops_api.py
# Frameworks: ruff, pytest
"""Laufzeitkonfiguration der calcops-Microservices aus Umgebungsvariablen."""

import os
from dataclasses import dataclass
from typing import cast

from services.shared.models import Operator

_OPERATORS = frozenset({"+", "-", "*", "/"})
_OPERATOR_ERROR = "CALC_OPERATOR muss genau einer der Werte +, -, * oder / sein."
_OTEL_SERVICE_NAMES = {
    "+": "calculator-add",
    "-": "calculator-sub",
    "*": "calculator-mul",
    "/": "calculator-div",
}


@dataclass(frozen=True)
class CalcopsSettings:
    """Unveränderliche Dienstparameter eines calcops-Microservices.

    Der Operator ist pro Prozess festgelegt und wird nicht im Request
    übertragen. Der OpenTelemetry-Service-Name ergibt sich standardmäßig aus
    dem Operator.
    """

    operator: Operator
    port: int = 8002
    service_name: str = ""
    otlp_grpc_endpoint: str | None = None
    auth_jwks_url: str = "http://frontend:8000/auth/jwks"
    auth_issuer: str = "http://frontend:8000"

    @classmethod
    def from_env(cls) -> "CalcopsSettings":
        """Liest die Konfiguration aus den Prozess-Umgebungsvariablen.

        Returns:
            Eine neue, validierte Konfigurationsinstanz.

        Raises:
            ValueError: Wenn ``CALC_OPERATOR`` fehlt oder ungültig ist.
        """
        raw_operator = os.environ.get("CALC_OPERATOR", "")
        if raw_operator not in _OPERATORS:
            raise ValueError(_OPERATOR_ERROR)
        operator = cast(Operator, raw_operator)
        otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        return cls(
            operator=operator,
            port=int(os.environ.get("CALC_PORT", "8002")),
            service_name=os.environ.get("OTEL_SERVICE_NAME") or _OTEL_SERVICE_NAMES[operator],
            otlp_grpc_endpoint=otlp_endpoint or None,
            auth_jwks_url=os.environ.get(
                "AUTH_JWKS_URL",
                "http://frontend:8000/auth/jwks",
            ),
            auth_issuer=os.environ.get("AUTH_ISSUER", "http://frontend:8000"),
        )
