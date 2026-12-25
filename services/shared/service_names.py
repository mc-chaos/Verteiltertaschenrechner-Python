#!/usr/bin/env python3
# Linting: ruff check services/shared/service_names.py
# Testing: pytest tests/unit/test_calcops_api.py tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Zentrale Zuordnung der Operatoren auf Container- und OTel-Service-Namen.

Die vier calcops-Microservices teilen sich ein Image, unterscheiden sich aber
in Container-Hostname und OpenTelemetry-Service-Name. Beide Zuordnungen leiten
sich aus einem einzigen Operator-Suffix ab, damit Backend und calcops
dieselben Werte nutzen.
"""

from services.shared.models import Operator

_CALC_PORT = 8002
_SUFFIXES: dict[Operator, str] = {"+": "add", "-": "sub", "*": "mul", "/": "div"}


def container_name(operator: Operator) -> str:
    """Liefert den Container-Hostnamen des calcops-Service für einen Operator.

    Args:
        operator: Rechenoperator (``+``, ``-``, ``*`` oder ``/``).

    Returns:
        Der Hostname, z. B. ``calc-add``.
    """
    return f"calc-{_SUFFIXES[operator]}"


def otel_service_name(operator: Operator) -> str:
    """Liefert den OpenTelemetry-Service-Namen des calcops-Service.

    Args:
        operator: Rechenoperator (``+``, ``-``, ``*`` oder ``/``).

    Returns:
        Der Service-Name, z. B. ``calculator-add``.
    """
    return f"calculator-{_SUFFIXES[operator]}"


def compute_url(operator: Operator, *, port: int = _CALC_PORT) -> str:
    """Liefert die interne Compute-URL des calcops-Service.

    Args:
        operator: Rechenoperator (``+``, ``-``, ``*`` oder ``/``).
        port: Listen-Port des calcops-Containers.

    Returns:
        Vollständige URL, z. B. ``http://calc-add:8002/compute``.
    """
    return f"http://{container_name(operator)}:{port}/compute"
