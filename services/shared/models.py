#!/usr/bin/env python3
# Linting: ruff check services/shared/models.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""Pydantic-Modelle für API- und SOAP-Eingaben sowie Persistenz-Datensätze.

Die Validierung erfolgt zentral über ``Decimal``. Numerische Strings,
Ganzzahlen und JSON-Fließkommazahlen werden akzeptiert; Fließkommazahlen
werden über ihre Dezimalrepräsentation konvertiert, um binäre
Rundungsüberraschungen zu vermeiden.
"""

from decimal import Decimal, InvalidOperation
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

Operator = Literal["+", "-", "*", "/"]

_MAX_MAGNITUDE = Decimal("1e12")
_MAX_FRACTIONAL_DIGITS = 10
_DIVISION_BY_ZERO_MESSAGE = "Null ist als Divisor nicht erlaubt."


def _to_decimal(value: object) -> Decimal:
    """Konvertiert einen Eingabewert verlustarm in ``Decimal``.

    Args:
        value: ``Decimal``, String, Ganzzahl oder Fließkommazahl.

    Returns:
        Der geparste Dezimalwert.

    Raises:
        ValueError: Wenn der Wert nicht konvertierbar, nicht endlich, zu groß
            oder mit mehr als zehn Nachkommastellen behaftet ist.
    """
    if isinstance(value, bool):
        raise ValueError("Boolesche Werte sind als Operanden nicht erlaubt.")
    if isinstance(value, Decimal):
        parsed = value
    elif isinstance(value, float):
        parsed = Decimal(str(value))
    elif isinstance(value, int):
        parsed = Decimal(value)
    elif isinstance(value, str):
        try:
            parsed = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError("Der Operand ist keine gültige Dezimalzahl.") from exc
    else:
        raise ValueError("Der Operand muss eine Zahl oder ein numerischer String sein.")

    if not parsed.is_finite():
        raise ValueError("Nur endliche Dezimalzahlen sind erlaubt (kein NaN oder Infinity).")
    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -_MAX_FRACTIONAL_DIGITS:
        raise ValueError("Maximal 10 Nachkommastellen sind erlaubt.")
    if abs(parsed) > _MAX_MAGNITUDE:
        raise ValueError("Der Betrag darf 1e12 nicht überschreiten.")
    return parsed


class _ValidatedOperands(BaseModel):
    """Basisklasse mit gemeinsamer Operanden- und Divisorvalidierung."""

    model_config = ConfigDict(frozen=True)

    operand_a: Decimal
    operator: Operator
    operand_b: Decimal

    def __init__(
        self,
        *,
        operand_a: Decimal | str | int | float,
        operator: Operator | str,
        operand_b: Decimal | str | int | float,
        **extra: object,
    ) -> None:
        """Nimmt rohe JSON- und XML-Werte an und überlässt Pydantic die Validierung."""
        values: dict[str, object] = {
            "operand_a": operand_a,
            "operator": operator,
            "operand_b": operand_b,
            **extra,
        }
        super().__init__(**values)

    @field_validator("operand_a", "operand_b", mode="before")
    @classmethod
    def _validate_operand(cls, value: object) -> Decimal:
        """Validiert einen Operanden und liefert ihn als ``Decimal``."""
        return _to_decimal(value)

    @model_validator(mode="after")
    def _reject_zero_divisor(self) -> Self:
        """Lehnt Division durch positive oder negative Null ab."""
        if self.operator == "/" and self.operand_b == 0:
            raise ValueError(_DIVISION_BY_ZERO_MESSAGE)
        return self


class CalculateApiRequest(_ValidatedOperands):
    """Eingabemodell für ``POST /api/calculate``."""

    def __init__(
        self,
        *,
        operand_a: Decimal | str | int | float,
        operator: Operator | str,
        operand_b: Decimal | str | int | float,
    ) -> None:
        """Nimmt Zahlwerte oder numerische Strings aus JSON entgegen."""
        super().__init__(operand_a=operand_a, operator=operator, operand_b=operand_b)


class SubmitCalculationCommand(_ValidatedOperands):
    """Auftrag für die SOAP-Operation ``SubmitCalculation``.

    ``owner_sub`` und ``owner_name`` stammen aus dem geprüften Bearer-Token
    und werden nicht aus dem SOAP-XML geparst.
    """

    calculation_id: UUID
    owner_sub: str = ""
    owner_name: str = ""

    def __init__(
        self,
        *,
        calculation_id: UUID | str,
        operand_a: Decimal | str | int | float,
        operator: Operator | str,
        operand_b: Decimal | str | int | float,
        owner_sub: str = "",
        owner_name: str = "",
    ) -> None:
        """Nimmt eine UUID oder deren String-Repräsentation und den Eigentümer entgegen."""
        super().__init__(
            calculation_id=calculation_id,
            operand_a=operand_a,
            operator=operator,
            operand_b=operand_b,
            owner_sub=owner_sub,
            owner_name=owner_name,
        )


class CalculationRecord(BaseModel):
    """Persistierter Berechnungsdatensatz mit String-Repräsentationen."""

    model_config = ConfigDict(frozen=True)

    calculation_id: UUID
    operand_a: str
    operator: Operator
    operand_b: str
    result: str
    created_at: str

    def __init__(
        self,
        *,
        calculation_id: UUID | str,
        operand_a: str,
        operator: Operator | str,
        operand_b: str,
        result: str,
        created_at: str,
    ) -> None:
        """Nimmt Rohdaten aus Datenbank und API entgegen."""
        values: dict[str, object] = {
            "calculation_id": calculation_id,
            "operand_a": operand_a,
            "operator": operator,
            "operand_b": operand_b,
            "result": result,
            "created_at": created_at,
        }
        super().__init__(**values)
