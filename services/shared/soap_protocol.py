#!/usr/bin/env python3
# Linting: ruff check services/shared/soap_protocol.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""SOAP-1.1-Protokoll, WSDL-Erzeugung und XXE-sicheres Parsen.

Alle eingehenden XML-Dokumente werden ausschließlich mit
``defusedxml.ElementTree`` geparst. Strukturelle Fehler, DTDs und Entities
führen zu :class:`SoapEnvelopeError`; fachlich ungültige Client-Eingaben zu
:class:`SoapClientFaultError`. Beide erben von ``ValueError``, damit Aufrufer
gemeinsam mit Pydantics ``ValidationError`` auf einen SOAP-Fault abbilden
können.
"""

import xml.etree.ElementTree as ElementTree
from uuid import UUID
from xml.sax.saxutils import quoteattr

from defusedxml import ElementTree as DefusedElementTree
from defusedxml.common import DefusedXmlException
from pydantic import ValidationError

from services.shared.models import SubmitCalculationCommand

SOAP_NAMESPACE = "http://schemas.xmlsoap.org/soap/envelope/"
CALC_NAMESPACE = "urn:verteilter-taschenrechner:soap:v1"
SOAP_ACTION_SUBMIT = "urn:verteilter-taschenrechner:soap:v1#SubmitCalculation"

_WSDL_NAMESPACE = "http://schemas.xmlsoap.org/wsdl/"
_WSDL_SOAP_NAMESPACE = "http://schemas.xmlsoap.org/wsdl/soap/"
_XSD_NAMESPACE = "http://www.w3.org/2001/XMLSchema"

ElementTree.register_namespace("soapenv", SOAP_NAMESPACE)
ElementTree.register_namespace("calc", CALC_NAMESPACE)


class SoapEnvelopeError(ValueError):
    """Der SOAP-Envelope ist strukturell ungültig oder unsicher."""


class SoapClientFaultError(ValueError):
    """Die SOAP-Anfrage enthält fachlich ungültige Client-Daten."""


class SoapServerFaultError(SoapEnvelopeError):
    """Das SOAP-Backend meldet einen Server-Fehler (5xx).

    Attributes:
        retry_after: Vom Backend signalisierte Wartezeit in Sekunden, falls
            bekannt.
    """

    def __init__(self, message: str, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


def _qualified(namespace: str, local_name: str) -> str:
    """Erzeugt einen Clark-Notation-Namen für ``ElementTree``."""
    return f"{{{namespace}}}{local_name}"


def _build_envelope() -> tuple[ElementTree.Element, ElementTree.Element]:
    """Erzeugt einen leeren SOAP-1.1-Envelope und gibt Body zurück."""
    envelope = ElementTree.Element(_qualified(SOAP_NAMESPACE, "Envelope"))
    body = ElementTree.SubElement(envelope, _qualified(SOAP_NAMESPACE, "Body"))
    return envelope, body


def _serialize(envelope: ElementTree.Element) -> bytes:
    """Serialisiert einen Envelope als UTF-8-Bytes mit XML-Deklaration."""
    return ElementTree.tostring(envelope, encoding="utf-8", xml_declaration=True)


def _parse_xml(xml_bytes: bytes) -> ElementTree.Element:
    """Parst XML XXE-sicher und übersetzt Parserfehler in ``SoapEnvelopeError``.

    Args:
        xml_bytes: Zu parsende XML-Bytes.

    Returns:
        Das Wurzelelement des Dokuments.

    Raises:
        SoapEnvelopeError: Bei nicht wohlgeformtem XML, DTDs, Entities oder
            anderen von ``defusedxml`` abgewiesenen Konstrukten.
    """
    try:
        return DefusedElementTree.fromstring(xml_bytes)
    except (DefusedXmlException, ElementTree.ParseError) as exc:
        raise SoapEnvelopeError(
            "SOAP-Envelope ist nicht wohlgeformt oder wurde aus Sicherheitsgründen abgewiesen."
        ) from exc


def _find_body(root: ElementTree.Element) -> ElementTree.Element:
    """Prüft das Envelope-Wurzelelement und liefert den SOAP-Body."""
    if root.tag != _qualified(SOAP_NAMESPACE, "Envelope"):
        raise SoapEnvelopeError("Das Wurzelelement ist kein SOAP-1.1-Envelope.")
    body = root.find(_qualified(SOAP_NAMESPACE, "Body"))
    if body is None:
        raise SoapEnvelopeError("Der SOAP-Envelope enthält keinen Body.")
    return body


def _required_text(parent: ElementTree.Element, local_name: str, label: str) -> str:
    """Liest ein verpflichtendes, nicht leeres Kindelement im Calc-Namensraum."""
    element = parent.find(_qualified(CALC_NAMESPACE, local_name))
    if element is None or element.text is None or not element.text.strip():
        raise SoapEnvelopeError(f"Pflichtfeld '{label}' fehlt im SOAP-Request.")
    return element.text.strip()


def _validation_message(exc: ValidationError) -> str:
    """Extrahiert die deutschen Validierungsmeldungen aus einem Pydantic-Fehler."""
    messages = [str(error["msg"]) for error in exc.errors()]
    return "; ".join(messages) if messages else "Ungültige Eingabewerte."


def generate_calculator_wsdl(service_url: str) -> str:
    """Erzeugt die formale WSDL-1.1-Beschreibung des Calculator-Service.

    Args:
        service_url: Öffentliche SOAP-Endpunkt-URL für ``soap:address``.

    Returns:
        Wohlgeformtes WSDL-1.1-Dokument als String.
    """
    location = quoteattr(service_url)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<wsdl:definitions xmlns:wsdl="{_WSDL_NAMESPACE}"
                  xmlns:soap="{_WSDL_SOAP_NAMESPACE}"
                  xmlns:xsd="{_XSD_NAMESPACE}"
                  xmlns:tns="{CALC_NAMESPACE}"
                  targetNamespace="{CALC_NAMESPACE}"
                  name="CalculatorSoapService">
  <wsdl:types>
    <xsd:schema targetNamespace="{CALC_NAMESPACE}" elementFormDefault="qualified">
      <xsd:element name="SubmitCalculationRequest">
        <xsd:complexType>
          <xsd:sequence>
            <xsd:element name="calculation_id" type="xsd:string"/>
            <xsd:element name="operand_a" type="xsd:string"/>
            <xsd:element name="operator" type="xsd:string"/>
            <xsd:element name="operand_b" type="xsd:string"/>
          </xsd:sequence>
        </xsd:complexType>
      </xsd:element>
      <xsd:element name="SubmitCalculationResponse">
        <xsd:complexType>
          <xsd:sequence>
            <xsd:element name="calculation_id" type="xsd:string"/>
            <xsd:element name="status" type="xsd:string"/>
          </xsd:sequence>
        </xsd:complexType>
      </xsd:element>
      <xsd:element name="SubmitCalculationFault">
        <xsd:complexType>
          <xsd:sequence>
            <xsd:element name="faultcode" type="xsd:string"/>
            <xsd:element name="faultstring" type="xsd:string"/>
          </xsd:sequence>
        </xsd:complexType>
      </xsd:element>
    </xsd:schema>
  </wsdl:types>
  <wsdl:message name="SubmitCalculationRequestMessage">
    <wsdl:part name="parameters" element="tns:SubmitCalculationRequest"/>
  </wsdl:message>
  <wsdl:message name="SubmitCalculationResponseMessage">
    <wsdl:part name="parameters" element="tns:SubmitCalculationResponse"/>
  </wsdl:message>
  <wsdl:message name="SubmitCalculationFaultMessage">
    <wsdl:part name="fault" element="tns:SubmitCalculationFault"/>
  </wsdl:message>
  <wsdl:portType name="CalculatorSoapPortType">
    <wsdl:operation name="SubmitCalculation">
      <wsdl:input message="tns:SubmitCalculationRequestMessage"/>
      <wsdl:output message="tns:SubmitCalculationResponseMessage"/>
      <wsdl:fault name="SubmitCalculationFault" message="tns:SubmitCalculationFaultMessage"/>
    </wsdl:operation>
  </wsdl:portType>
  <wsdl:binding name="CalculatorSoapBinding" type="tns:CalculatorSoapPortType">
    <soap:binding style="document" transport="http://schemas.xmlsoap.org/soap/http"/>
    <wsdl:operation name="SubmitCalculation">
      <soap:operation soapAction="{SOAP_ACTION_SUBMIT}"/>
      <wsdl:input>
        <soap:body use="literal"/>
      </wsdl:input>
      <wsdl:output>
        <soap:body use="literal"/>
      </wsdl:output>
      <wsdl:fault name="SubmitCalculationFault">
        <soap:fault name="SubmitCalculationFault" use="literal"/>
      </wsdl:fault>
    </wsdl:operation>
  </wsdl:binding>
  <wsdl:service name="CalculatorSoapService">
    <wsdl:port name="CalculatorSoapPort" binding="tns:CalculatorSoapBinding">
      <soap:address location={location}/>
    </wsdl:port>
  </wsdl:service>
</wsdl:definitions>
"""


def build_submit_request_xml(cmd: SubmitCalculationCommand) -> bytes:
    """Serialisiert einen Berechnungsauftrag als SOAP-1.1-Request.

    Args:
        cmd: Zu übertragender, bereits validierter Auftrag.

    Returns:
        UTF-8-kodierte XML-Bytes mit SOAP-Envelope und Calc-Body.
    """
    envelope, body = _build_envelope()
    request = ElementTree.SubElement(
        body,
        _qualified(CALC_NAMESPACE, "SubmitCalculationRequest"),
    )
    ElementTree.SubElement(
        request,
        _qualified(CALC_NAMESPACE, "calculation_id"),
    ).text = str(cmd.calculation_id)
    ElementTree.SubElement(request, _qualified(CALC_NAMESPACE, "operand_a")).text = str(
        cmd.operand_a
    )
    ElementTree.SubElement(request, _qualified(CALC_NAMESPACE, "operator")).text = cmd.operator
    ElementTree.SubElement(request, _qualified(CALC_NAMESPACE, "operand_b")).text = str(
        cmd.operand_b
    )
    return _serialize(envelope)


def parse_submit_request_xml(xml_bytes: bytes) -> SubmitCalculationCommand:
    """Parst einen SOAP-Request XXE-sicher und validiert die Auftragsdaten.

    Args:
        xml_bytes: Eingehende XML-Bytes.

    Returns:
        Der validierte Berechnungsauftrag.

    Raises:
        SoapEnvelopeError: Bei unsicherem, nicht wohlgeformtem oder
            strukturell unvollständigem XML.
        SoapClientFaultError: Bei fachlich ungültigen Werten wie einer
            ungültigen UUID, einem unbekannten Operator oder Division durch
            Null.
    """
    root = _parse_xml(xml_bytes)
    body = _find_body(root)
    request = body.find(_qualified(CALC_NAMESPACE, "SubmitCalculationRequest"))
    if request is None:
        raise SoapEnvelopeError("SOAP-Body enthält keinen SubmitCalculationRequest.")

    raw_id = _required_text(request, "calculation_id", "calculation_id")
    try:
        calculation_id = UUID(raw_id)
    except ValueError as exc:
        raise SoapClientFaultError("calculation_id ist keine gültige UUID.") from exc

    try:
        return SubmitCalculationCommand(
            calculation_id=calculation_id,
            operand_a=_required_text(request, "operand_a", "operand_a"),
            operator=_required_text(request, "operator", "operator"),
            operand_b=_required_text(request, "operand_b", "operand_b"),
        )
    except ValidationError as exc:
        raise SoapClientFaultError(_validation_message(exc)) from exc


def build_submit_response_xml(calculation_id: UUID, status: str = "accepted") -> bytes:
    """Serialisiert die synchrone Annahme-Bestätigung als SOAP-Response.

    Args:
        calculation_id: UUID des angenommenen Auftrags.
        status: Status-Text, standardmäßig ``accepted``.

    Returns:
        UTF-8-kodierte XML-Bytes.
    """
    envelope, body = _build_envelope()
    response = ElementTree.SubElement(
        body,
        _qualified(CALC_NAMESPACE, "SubmitCalculationResponse"),
    )
    ElementTree.SubElement(
        response,
        _qualified(CALC_NAMESPACE, "calculation_id"),
    ).text = str(calculation_id)
    ElementTree.SubElement(response, _qualified(CALC_NAMESPACE, "status")).text = status
    return _serialize(envelope)


def build_soap_fault_xml(fault_code: str, fault_string: str) -> bytes:
    """Serialisiert einen standardkonformen SOAP-1.1-Fault.

    Args:
        fault_code: Fault-Code, typischerweise ``soapenv:Client``.
        fault_string: Deutschsprachige Fehlerbeschreibung; wird XML-escaped.

    Returns:
        UTF-8-kodierte XML-Bytes.
    """
    envelope, body = _build_envelope()
    fault = ElementTree.SubElement(body, _qualified(SOAP_NAMESPACE, "Fault"))
    ElementTree.SubElement(fault, "faultcode").text = fault_code
    ElementTree.SubElement(fault, "faultstring").text = fault_string
    return _serialize(envelope)


def _fault_child_text(fault: ElementTree.Element, local_name: str) -> str | None:
    """Liest ein Fault-Kindelement unqualifiziert oder im SOAP-Namensraum."""
    text = fault.findtext(local_name)
    if text is None:
        text = fault.findtext(_qualified(SOAP_NAMESPACE, local_name))
    return text


def parse_submit_response_or_fault(
    status_code: int,
    xml_bytes: bytes,
    *,
    retry_after: int | None = None,
) -> UUID:
    """Parst eine SOAP-Antwort und liefert die ``calculation_id``.

    Args:
        status_code: HTTP-Statuscode der SOAP-Antwort.
        xml_bytes: XML-Bytes der Antwort.
        retry_after: Vom Backend signalisierte Wartezeit in Sekunden.

    Returns:
        UUID des angenommenen Auftrags.

    Raises:
        SoapEnvelopeError: Bei nicht wohlgeformter oder strukturell
            unvollständiger Antwort.
        SoapServerFaultError: Wenn die Antwort einen Server-Fault oder einen
            HTTP-Status ab 500 signalisiert.
        SoapClientFaultError: Wenn die Antwort einen SOAP-Fault oder einen
            HTTP-Fehlerstatus signalisiert.
    """
    root = _parse_xml(xml_bytes)
    body = _find_body(root)
    fault = body.find(_qualified(SOAP_NAMESPACE, "Fault"))
    if fault is not None:
        fault_code = _fault_child_text(fault, "faultcode") or "soapenv:Client"
        fault_string = _fault_child_text(fault, "faultstring") or "Unbekannter SOAP-Fault."
        fault_kind = fault_code.rsplit(":", 1)[-1].strip().lower()
        if fault_kind == "server" or status_code >= 500:
            raise SoapServerFaultError(
                f"SOAP Server-Fehler ({fault_code}): {fault_string}", retry_after
            )
        if fault_kind == "client":
            raise SoapClientFaultError(fault_string)
        raise SoapClientFaultError(f"{fault_code}: {fault_string}")
    if status_code >= 500:
        raise SoapServerFaultError(f"SOAP-Aufruf fehlgeschlagen (HTTP {status_code}).", retry_after)
    if status_code >= 400:
        raise SoapClientFaultError(f"SOAP-Aufruf fehlgeschlagen (HTTP {status_code}).")

    response = body.find(_qualified(CALC_NAMESPACE, "SubmitCalculationResponse"))
    if response is None:
        raise SoapEnvelopeError("SOAP-Body enthält keine SubmitCalculationResponse.")
    raw_id = _required_text(response, "calculation_id", "calculation_id")
    try:
        return UUID(raw_id)
    except ValueError as exc:
        raise SoapEnvelopeError("Die Antwort enthält keine gültige calculation_id.") from exc
