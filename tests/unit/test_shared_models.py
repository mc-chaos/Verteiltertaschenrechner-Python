#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_shared_models.py
# Testing: pytest tests/unit/test_shared_models.py
# Frameworks: ruff, pytest

"""Unit-Tests für SubmitCalculationCommand (TASK-56): der validierte gRPC-Auftrag."""

from decimal import Decimal
from typing import Any, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from services.shared.models import SubmitCalculationCommand

_UUID_BEISPIEL = "123e4567-e89b-12d3-a456-426614174000"


def _baue_auftrag(**felder: object) -> SubmitCalculationCommand:
    """Konstruiert den Auftrag mit beliebigen Feldern, auch unbekannten.

    Beispiel:
        >>> _baue_auftrag(calculation_id=_UUID_BEISPIEL, operand_a="1", operator="+", operand_b="2")
        SubmitCalculationCommand(...)
    """
    # Bewusst untypisierte Übergabe: Die Tests prüfen gerade ungültige Feldtypen.
    return SubmitCalculationCommand(**cast("dict[str, Any]", felder))


def _gueltige_felder() -> dict[str, object]:
    """Liefert die Grundfelder eines gültigen Auftrags.

    Beispiel:
        >>> _gueltige_felder()["operator"]
        '+'
    """
    return {
        "calculation_id": _UUID_BEISPIEL,
        "operand_a": "12.5",
        "operator": "+",
        "operand_b": "4",
    }


@pytest.mark.parametrize(
    ("operator", "operand_a", "operand_b", "erwartet_a", "erwartet_b"),
    [
        ("+", "12.5", "4", Decimal("12.5"), Decimal("4")),
        ("-", "12.5", "4", Decimal("12.5"), Decimal("4")),
        ("*", "12.5", "4", Decimal("12.5"), Decimal("4")),
        ("/", "12.5", "4", Decimal("12.5"), Decimal("4")),
    ],
)
def test_gueltiger_auftrag_normalisiert_felder(
    operator: str,
    operand_a: str,
    operand_b: str,
    erwartet_a: Decimal,
    erwartet_b: Decimal,
) -> None:
    """Gültige Eingaben werden zu UUID, Decimal und Operator normalisiert."""
    auftrag = _baue_auftrag(
        calculation_id=_UUID_BEISPIEL,
        operand_a=operand_a,
        operator=operator,
        operand_b=operand_b,
    )
    assert isinstance(auftrag.calculation_id, UUID)
    assert auftrag.calculation_id == UUID(_UUID_BEISPIEL)
    assert isinstance(auftrag.operand_a, Decimal)
    assert auftrag.operand_a == erwartet_a
    assert isinstance(auftrag.operand_b, Decimal)
    assert auftrag.operand_b == erwartet_b
    assert auftrag.operator == operator


def test_uuid_grossschreibung_wird_normalisiert() -> None:
    """Eine groß geschriebene UUID wird akzeptiert und kleingeschrieben normalisiert."""
    auftrag = _baue_auftrag(
        calculation_id=_UUID_BEISPIEL.upper(),
        operand_a="12.5",
        operator="+",
        operand_b="4",
    )
    assert auftrag.calculation_id == UUID(_UUID_BEISPIEL)
    assert str(auftrag.calculation_id) == _UUID_BEISPIEL


def test_auftrag_ist_unveraenderlich() -> None:
    """Das Modell ist frozen: Eine Feldzuweisung wirft ValidationError."""
    auftrag = _baue_auftrag(**_gueltige_felder())
    with pytest.raises(ValidationError):
        auftrag.operand_a = Decimal("1")


def test_zusatzfeld_wird_abgelehnt() -> None:
    """Unbekannte Felder (extra='forbid') werfen ValidationError."""
    felder = _gueltige_felder()
    felder["foo"] = "bar"
    with pytest.raises(ValidationError):
        _baue_auftrag(**felder)


@pytest.mark.parametrize(
    "wert",
    [12, 12.5, None, True],
    ids=["int", "float", "none", "bool"],
)
def test_operand_muss_string_sein(wert: object) -> None:
    """Nicht-String-Operanden werfen ValidationError."""
    felder = _gueltige_felder()
    felder["operand_a"] = wert
    with pytest.raises(ValidationError):
        _baue_auftrag(**felder)


@pytest.mark.parametrize(
    "raw",
    ["", "1e3", "NaN", "Infinity", "0.00000000001", "1000000000001"],
    ids=["leer", "exponent", "nan", "infinity", "zu-viele-nachkommastellen", "zu-gross"],
)
def test_ungueltiger_operand_string(raw: str) -> None:
    """Leere, nicht endliche, zu präzise oder zu große Operanden werfen ValidationError."""
    felder = _gueltige_felder()
    felder["operand_b"] = raw
    with pytest.raises(ValidationError):
        _baue_auftrag(**felder)


def test_operand_mit_leerzeichen_wird_gestrippt() -> None:
    """parse_operand strippt: Umgebende Leerzeichen sind erlaubt, kein Fehlerfall."""
    auftrag = _baue_auftrag(
        calculation_id=_UUID_BEISPIEL,
        operand_a=" 12.5 ",
        operator="+",
        operand_b="4",
    )
    assert auftrag.operand_a == Decimal("12.5")


@pytest.mark.parametrize("raw", ["1000000000000", "1.1234567890"])
def test_operand_grenzwerte_sind_erlaubt(raw: str) -> None:
    """Betrag genau 1e12 und genau 10 Nachkommastellen bleiben gültig."""
    felder = _gueltige_felder()
    felder["operand_a"] = raw
    auftrag = _baue_auftrag(**felder)
    assert auftrag.operand_a == Decimal(raw)


@pytest.mark.parametrize("operator", ["%", "", "++", "plus"])
def test_ungueltiger_operator(operator: str) -> None:
    """Nur +, -, *, / sind erlaubt; alles andere wirft ValidationError."""
    felder = _gueltige_felder()
    felder["operator"] = operator
    with pytest.raises(ValidationError):
        _baue_auftrag(**felder)


@pytest.mark.parametrize("calculation_id", ["not-a-uuid", "", None])
def test_ungueltige_calculation_id(calculation_id: object) -> None:
    """Keine gültige UUID: ValidationError."""
    felder = _gueltige_felder()
    felder["calculation_id"] = calculation_id
    with pytest.raises(ValidationError):
        _baue_auftrag(**felder)


@pytest.mark.parametrize("null_operand", ["0", "0.0", "-0.0"])
def test_division_durch_null_wird_abgelehnt(null_operand: str) -> None:
    """FR-002: '/' mit operand_b == 0 (auch -0.0) wirft ValidationError."""
    felder = _gueltige_felder()
    felder["operator"] = "/"
    felder["operand_b"] = null_operand
    with pytest.raises(ValidationError):
        _baue_auftrag(**felder)


def test_subtraktion_mit_null_ist_erlaubt() -> None:
    """Die Null-Regel verbietet nur die Division: '5 - 0' bleibt gültig."""
    auftrag = _baue_auftrag(
        calculation_id=_UUID_BEISPIEL,
        operand_a="5",
        operator="-",
        operand_b="0",
    )
    assert auftrag.operand_b == Decimal("0")


def test_division_durch_kleinen_wert_ist_erlaubt() -> None:
    """'/ 0.0000000001' ist keine Division durch null und bleibt gültig."""
    auftrag = _baue_auftrag(
        calculation_id=_UUID_BEISPIEL,
        operand_a="1",
        operator="/",
        operand_b="0.0000000001",
    )
    assert auftrag.operand_b == Decimal("0.0000000001")


@pytest.mark.parametrize("fehlendes_feld", ["calculation_id", "operand_a", "operator", "operand_b"])
def test_fehlendes_feld_wirft_validation_error(fehlendes_feld: str) -> None:
    """Jedes Pflichtfeld muss angegeben sein; sonst ValidationError."""
    felder = _gueltige_felder()
    del felder[fehlendes_feld]
    with pytest.raises(ValidationError):
        _baue_auftrag(**felder)
