#!/usr/bin/env python3
# Linting: ruff check services/shared/__init__.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""Gemeinsamer Domänen-Kern für API-, SOAP- und Observability-Code.

Die zentralen Modelle, Arithmetik-, SOAP- und OTel-Helfer werden hier
gebündelt, damit ``frontend`` und ``backend`` dieselben Typen und
Fehlerklassen nutzen können.
"""

from services.shared.decimal_math import compute_result, format_decimal_fixed
from services.shared.models import CalculateApiRequest, CalculationRecord, SubmitCalculationCommand
from services.shared.soap_protocol import (
    CALC_NAMESPACE,
    SOAP_ACTION_SUBMIT,
    SOAP_NAMESPACE,
    SoapClientFaultError,
    SoapEnvelopeError,
    build_soap_fault_xml,
    build_submit_request_xml,
    build_submit_response_xml,
    generate_calculator_wsdl,
    parse_submit_request_xml,
    parse_submit_response_or_fault,
)

__all__ = [
    "CALC_NAMESPACE",
    "SOAP_ACTION_SUBMIT",
    "SOAP_NAMESPACE",
    "CalculateApiRequest",
    "CalculationRecord",
    "SoapClientFaultError",
    "SoapEnvelopeError",
    "SubmitCalculationCommand",
    "build_soap_fault_xml",
    "build_submit_request_xml",
    "build_submit_response_xml",
    "compute_result",
    "format_decimal_fixed",
    "generate_calculator_wsdl",
    "parse_submit_request_xml",
    "parse_submit_response_or_fault",
]
