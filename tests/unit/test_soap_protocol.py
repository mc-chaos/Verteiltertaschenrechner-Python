#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_soap_protocol.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""Unit-Tests für das SOAP-1.1-Protokoll inklusive XXE-Schutz und WSDL."""

from uuid import UUID

import pytest
from defusedxml import ElementTree as DefusedElementTree
from pydantic import ValidationError

from services.shared.models import SubmitCalculationCommand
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

_CALCULATION_ID = UUID("550e8400-e29b-41d4-a716-446655440000")
_WSDL_NAMESPACE = "http://schemas.xmlsoap.org/wsdl/"


def _make_command() -> SubmitCalculationCommand:
    """Erzeugt einen gültigen SOAP-Befehl für Tests."""
    return SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="12.5",
        operator="*",
        operand_b="4",
    )


def test_namespace_constants_are_stable() -> None:
    """Die öffentlichen SOAP-Konstanten entsprechen der Spezifikation."""
    assert SOAP_NAMESPACE == "http://schemas.xmlsoap.org/soap/envelope/"
    assert CALC_NAMESPACE == "urn:verteilter-taschenrechner:soap:v1"
    assert SOAP_ACTION_SUBMIT == "urn:verteilter-taschenrechner:soap:v1#SubmitCalculation"


def test_submit_request_roundtrip() -> None:
    """Ein erzeugter Request-Envelope lässt sich verlustfrei wieder parsen."""
    command = _make_command()
    xml_bytes = build_submit_request_xml(command)
    assert b"SubmitCalculationRequest" in xml_bytes
    parsed = parse_submit_request_xml(xml_bytes)
    assert parsed == command


def test_submit_request_builder_accepts_cmd_keyword() -> None:
    """Der Builder akzeptiert das im Brief festgelegte Schlüsselwort ``cmd``."""
    command = _make_command()
    xml_bytes = build_submit_request_xml(cmd=command)
    assert parse_submit_request_xml(xml_bytes) == command


def test_xxe_payload_rejected_safely() -> None:
    """Ein XXE-Payload wird von defusedxml kontrolliert abgewiesen."""
    malicious = (
        b'<?xml version="1.0"?>'
        b'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///nonexistent-xxe-probe">]>'
        b"<Envelope>&xxe;</Envelope>"
    )
    with pytest.raises(SoapEnvelopeError):
        parse_submit_request_xml(malicious)


def test_malformed_xml_rejected() -> None:
    """Nicht wohlgeformtes XML führt zu SoapEnvelopeError."""
    with pytest.raises(SoapEnvelopeError):
        parse_submit_request_xml(b"<Envelope><Body>")


def test_missing_request_element_rejected_as_envelope_error() -> None:
    """Ein leerer SOAP-Body ohne SubmitCalculationRequest ist ein Envelope-Fehler."""
    empty_body = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
        b"<soapenv:Body/></soapenv:Envelope>"
    )
    with pytest.raises(SoapEnvelopeError):
        parse_submit_request_xml(empty_body)


def test_missing_field_rejected_as_envelope_error() -> None:
    """Ein fehlendes Pflichtfeld wird als Envelope-Fehler gemeldet."""
    incomplete = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        b'xmlns:calc="urn:verteilter-taschenrechner:soap:v1"><soapenv:Body>'
        b"<calc:SubmitCalculationRequest><calc:operand_a>1</calc:operand_a>"
        b"</calc:SubmitCalculationRequest></soapenv:Body></soapenv:Envelope>"
    )
    with pytest.raises(SoapEnvelopeError):
        parse_submit_request_xml(incomplete)


def test_invalid_domain_value_raises_client_fault() -> None:
    """Division durch Null im Request wird als Client-Fault gemeldet."""
    zero_divisor = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        b'xmlns:calc="urn:verteilter-taschenrechner:soap:v1"><soapenv:Body>'
        b"<calc:SubmitCalculationRequest>"
        b"<calc:calculation_id>550e8400-e29b-41d4-a716-446655440000</calc:calculation_id>"
        b"<calc:operand_a>1</calc:operand_a><calc:operator>/</calc:operator>"
        b"<calc:operand_b>0</calc:operand_b></calc:SubmitCalculationRequest>"
        b"</soapenv:Body></soapenv:Envelope>"
    )
    with pytest.raises(SoapClientFaultError, match="Null"):
        parse_submit_request_xml(zero_divisor)


def test_invalid_uuid_raises_client_fault() -> None:
    """Eine ungültige calculation_id ist ein Client-Fault."""
    invalid_id = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        b'xmlns:calc="urn:verteilter-taschenrechner:soap:v1"><soapenv:Body>'
        b"<calc:SubmitCalculationRequest><calc:calculation_id>keine-uuid</calc:calculation_id>"
        b"<calc:operand_a>1</calc:operand_a><calc:operator>+</calc:operator>"
        b"<calc:operand_b>2</calc:operand_b></calc:SubmitCalculationRequest>"
        b"</soapenv:Body></soapenv:Envelope>"
    )
    with pytest.raises(SoapClientFaultError, match="UUID"):
        parse_submit_request_xml(invalid_id)


def test_response_roundtrip_returns_calculation_id() -> None:
    """Die Erfolgsantwort wird korrekt als UUID gelesen."""
    xml_bytes = build_submit_response_xml(_CALCULATION_ID)
    assert b"accepted" in xml_bytes
    assert parse_submit_response_or_fault(202, xml_bytes) == _CALCULATION_ID


def test_fault_response_raises_client_fault() -> None:
    """Eine SOAP-Fault-Antwort wird als SoapClientFaultError weitergereicht."""
    xml_bytes = build_soap_fault_xml("soapenv:Client", "Ungültige Eingabe")
    with pytest.raises(SoapClientFaultError, match="Ungültige Eingabe"):
        parse_submit_response_or_fault(400, xml_bytes)


def test_fault_xml_escapes_special_characters() -> None:
    """Fault-Texte mit XML-Sonderzeichen bleiben nach dem Parsen unverändert."""
    xml_bytes = build_soap_fault_xml("soapenv:Client", "Wert < 0 & ungültig")
    root = DefusedElementTree.fromstring(xml_bytes)
    message = root.findtext(
        f".//{{{SOAP_NAMESPACE}}}Fault/faultstring",
    )
    assert message == "Wert < 0 & ungültig"


def test_http_4xx_without_fault_raises_client_fault() -> None:
    """Ein HTTP-4xx-Status ohne Fault-Body ist ein Client-Fault."""
    xml_bytes = build_submit_response_xml(_CALCULATION_ID)
    with pytest.raises(SoapClientFaultError, match="HTTP 400"):
        parse_submit_response_or_fault(400, xml_bytes)


def test_server_fault_raises_envelope_error() -> None:
    """Ein ``soapenv:Server``-Fault wird als Envelope-Fehler fuer HTTP 502 gemeldet."""
    xml_bytes = build_soap_fault_xml("soapenv:Server", "Backend ausgefallen")
    with pytest.raises(SoapEnvelopeError, match="Server-Fehler"):
        parse_submit_response_or_fault(500, xml_bytes)


def test_http_500_without_fault_raises_envelope_error() -> None:
    """Ein HTTP-500-Status ohne Fault-Body wird als Envelope-Fehler fuer HTTP 502 gemeldet."""
    xml_bytes = build_submit_response_xml(_CALCULATION_ID)
    with pytest.raises(SoapEnvelopeError, match="HTTP 500"):
        parse_submit_response_or_fault(500, xml_bytes)


def test_response_without_calculation_id_is_envelope_error() -> None:
    """Eine Antwort ohne calculation_id ist ein Envelope-Fehler."""
    empty_response = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        b'xmlns:calc="urn:verteilter-taschenrechner:soap:v1"><soapenv:Body>'
        b"<calc:SubmitCalculationResponse><calc:status>accepted</calc:status>"
        b"</calc:SubmitCalculationResponse></soapenv:Body></soapenv:Envelope>"
    )
    with pytest.raises(SoapEnvelopeError):
        parse_submit_response_or_fault(202, empty_response)


def test_wsdl_is_wellformed_and_contains_contract() -> None:
    """Die generierte WSDL 1.1 ist wohlgeformt und enthält alle Vertragselemente."""
    service_url = "http://localhost:8001/ws/calculator"
    wsdl = generate_calculator_wsdl(service_url)
    root = DefusedElementTree.fromstring(wsdl.encode("utf-8"))
    assert root.tag == f"{{{_WSDL_NAMESPACE}}}definitions"
    assert root.get("targetNamespace") == CALC_NAMESPACE

    services = root.findall(f"{{{_WSDL_NAMESPACE}}}service")
    assert [service.get("name") for service in services] == ["CalculatorSoapService"]

    operations = root.findall(f".//{{{_WSDL_NAMESPACE}}}operation")
    assert any(operation.get("name") == "SubmitCalculation" for operation in operations)

    addresses = root.findall(".//{http://schemas.xmlsoap.org/wsdl/soap/}address")
    assert [address.get("location") for address in addresses] == [service_url]


def test_wsdl_escapes_service_url_attribute() -> None:
    """Sonderzeichen in der Service-URL werden als XML-Attribut korrekt escaped."""
    service_url = 'http://localhost:8001/ws/calculator?x="1"&y=2'
    wsdl = generate_calculator_wsdl(service_url)
    root = DefusedElementTree.fromstring(wsdl.encode("utf-8"))
    addresses = root.findall(".//{http://schemas.xmlsoap.org/wsdl/soap/}address")
    assert [address.get("location") for address in addresses] == [service_url]


def test_submit_command_still_uses_pydantic_validation() -> None:
    """Die Modellvalidierung bleibt für ungültige Operatoren aktiv."""
    with pytest.raises(ValidationError):
        SubmitCalculationCommand(
            calculation_id=_CALCULATION_ID,
            operand_a="1",
            operator="%",
            operand_b="2",
        )
