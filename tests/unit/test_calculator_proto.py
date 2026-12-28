#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_calculator_proto.py
# Testing: pytest tests/unit/test_calculator_proto.py
# Frameworks: ruff, pytest

"""Unit-Tests für den gRPC-Proto-Vertrag (TASK-56, ADR-013): Deskriptor und Roundtrips."""

from collections.abc import Callable
from pathlib import PurePosixPath
from typing import Protocol, cast

from google.protobuf.descriptor import FieldDescriptor

from services.shared.proto import calculator_pb2, calculator_pb2_grpc

_REQUEST_FELDER = ("calculation_id", "operand_a", "operator", "operand_b")
_RESPONSE_FELDER = ("calculation_id", "status")


class _RequestNachricht(Protocol):
    """Typschnittstelle der dynamisch gebauten SubmitCalculationRequest-Klasse."""

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str

    # protobuf-API-Namen bewusst übernommen, daher keine snake_case-Umbenennung.
    def SerializeToString(self) -> bytes: ...  # noqa: N802

    def ParseFromString(self, serialized: bytes) -> int: ...  # noqa: N802


class _ResponseNachricht(Protocol):
    """Typschnittstelle der dynamisch gebauten SubmitCalculationResponse-Klasse."""

    calculation_id: str
    status: str

    # protobuf-API-Namen bewusst übernommen, daher keine snake_case-Umbenennung.
    def SerializeToString(self) -> bytes: ...  # noqa: N802

    def ParseFromString(self, serialized: bytes) -> int: ...  # noqa: N802


def _request_klasse() -> type[_RequestNachricht]:
    """Holt die Request-Klasse aus dem generierten Modul (dynamisch gebaut)."""
    # Die Klasse entsteht erst zur Laufzeit im Modul; pyright kennt sie statisch nicht.
    return cast(
        "type[_RequestNachricht]",
        calculator_pb2.SubmitCalculationRequest,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )


def _response_klasse() -> type[_ResponseNachricht]:
    """Holt die Response-Klasse aus dem generierten Modul (dynamisch gebaut)."""
    # Die Klasse entsteht erst zur Laufzeit im Modul; pyright kennt sie statisch nicht.
    return cast(
        "type[_ResponseNachricht]",
        calculator_pb2.SubmitCalculationResponse,  # pyright: ignore[reportUnknownMemberType, reportAttributeAccessIssue]
    )


def test_proto_module_importierbar() -> None:
    """Beide generierten Module sind importierbar und tragen ihre Vertragselemente."""
    assert hasattr(calculator_pb2, "DESCRIPTOR")
    assert hasattr(calculator_pb2, "SubmitCalculationRequest")
    assert hasattr(calculator_pb2, "SubmitCalculationResponse")
    assert hasattr(calculator_pb2_grpc, "CalculatorServiceStub")


def test_descriptor_package_und_dateiname() -> None:
    """Der Deskriptor gehört zum Package calculator und zur Datei calculator.proto."""
    assert calculator_pb2.DESCRIPTOR.package == "calculator"
    assert PurePosixPath(calculator_pb2.DESCRIPTOR.name).name == "calculator.proto"


def test_service_vertrag_submit_calculation() -> None:
    """Genau ein Service CalculatorService mit genau einem RPC SubmitCalculation."""
    services = calculator_pb2.DESCRIPTOR.services_by_name
    assert list(services) == ["CalculatorService"]
    service = services["CalculatorService"]
    assert list(service.methods_by_name) == ["SubmitCalculation"]
    methode = service.methods_by_name["SubmitCalculation"]
    assert methode.input_type.full_name == "calculator.SubmitCalculationRequest"
    assert methode.output_type.full_name == "calculator.SubmitCalculationResponse"


def test_nachrichten_gehoeren_zum_package_calculator() -> None:
    """Request und Response sind im Package calculator definiert."""
    nachrichten = calculator_pb2.DESCRIPTOR.message_types_by_name
    assert "SubmitCalculationRequest" in nachrichten
    assert "SubmitCalculationResponse" in nachrichten
    assert (
        nachrichten["SubmitCalculationRequest"].full_name == "calculator.SubmitCalculationRequest"
    )
    assert (
        nachrichten["SubmitCalculationResponse"].full_name == "calculator.SubmitCalculationResponse"
    )


def test_request_felder_sind_strings() -> None:
    """Alle vier Request-Felder existieren und haben den Typ TYPE_STRING."""
    felder = calculator_pb2.DESCRIPTOR.message_types_by_name[
        "SubmitCalculationRequest"
    ].fields_by_name
    assert tuple(felder) == _REQUEST_FELDER
    for name in _REQUEST_FELDER:
        assert felder[name].type == FieldDescriptor.TYPE_STRING


def test_response_felder_sind_strings() -> None:
    """Beide Response-Felder existieren und haben den Typ TYPE_STRING."""
    felder = calculator_pb2.DESCRIPTOR.message_types_by_name[
        "SubmitCalculationResponse"
    ].fields_by_name
    assert tuple(felder) == _RESPONSE_FELDER
    for name in _RESPONSE_FELDER:
        assert felder[name].type == FieldDescriptor.TYPE_STRING


def test_request_defaults_sind_leere_strings() -> None:
    """Proto3-Defaults: Eine leere Request liefert für jedes Feld den Leerstring."""
    request = _request_klasse()()
    assert request.calculation_id == ""
    assert request.operand_a == ""
    assert request.operator == ""
    assert request.operand_b == ""


def test_request_roundtrip_erhaelt_alle_felder() -> None:
    """SerializeToString + ParseFromString liefert die gesetzten Werte identisch zurück."""
    request = _request_klasse()()
    request.calculation_id = "123e4567-e89b-12d3-a456-426614174000"
    request.operand_a = "12.5"
    request.operator = "+"
    request.operand_b = "4"
    gelesen = _request_klasse()()
    gelesen.ParseFromString(request.SerializeToString())
    assert gelesen.calculation_id == "123e4567-e89b-12d3-a456-426614174000"
    assert gelesen.operand_a == "12.5"
    assert gelesen.operator == "+"
    assert gelesen.operand_b == "4"


def test_response_roundtrip_erhaelt_alle_felder() -> None:
    """Die Response übersteht die Serialisierung mit identischen Werten."""
    response = _response_klasse()()
    response.calculation_id = "123e4567-e89b-12d3-a456-426614174000"
    response.status = "accepted"
    gelesen = _response_klasse()()
    gelesen.ParseFromString(response.SerializeToString())
    assert gelesen.calculation_id == "123e4567-e89b-12d3-a456-426614174000"
    assert gelesen.status == "accepted"


def test_response_defaults_sind_leere_strings() -> None:
    """Proto3-Defaults: Eine leere Response liefert für beide Felder den Leerstring."""
    response = _response_klasse()()
    assert response.calculation_id == ""
    assert response.status == ""


def test_stub_und_servicer_existieren() -> None:
    """Stub und Servicer sind Klassen; der Servicer deklariert SubmitCalculation."""
    assert isinstance(calculator_pb2_grpc.CalculatorServiceStub, type)
    assert isinstance(calculator_pb2_grpc.CalculatorServiceServicer, type)
    assert hasattr(calculator_pb2_grpc.CalculatorServiceServicer, "SubmitCalculation")


def test_servicer_registrierung_ist_aufrufbar() -> None:
    """add_CalculatorServiceServicer_to_server existiert und ist aufrufbar."""
    # Generierter Code ohne Typannotationen; der Cast macht die Prüfabsicht explizit.
    registrierung = cast(
        "Callable[[object, object], None]",
        calculator_pb2_grpc.add_CalculatorServiceServicer_to_server,  # pyright: ignore[reportUnknownMemberType]
    )
    assert callable(registrierung)
