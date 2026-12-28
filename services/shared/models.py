#!/usr/bin/env python3
# Linting: ruff check services/shared/models.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Typisiertes Pydantic-Modell für den gRPC-Berechnungsauftrag.

``SubmitCalculationCommand`` validiert den Request des ``CalculatorService``:
eine ``calculation_id`` als UUID, zwei Operanden als ``Decimal`` und einen der
vier Operatoren ``+``, ``-``, ``*`` oder ``/``. Ungültige Eingaben — darunter
eine Division durch null — werfen einen ``ValidationError``.
"""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from services.shared.decimal_math import Operator, parse_operand


class SubmitCalculationCommand(BaseModel):
    """Der validierte Berechnungsauftrag des ``CalculatorService``.

    Das Modell bildet den Request des gRPC-RPC ``SubmitCalculation`` ab:
    eine ``calculation_id`` als UUID, zwei Operanden als ``Decimal`` und
    einen Operator aus ``+``, ``-``, ``*`` oder ``/``.

    Beispiel:
        >>> SubmitCalculationCommand(
        ...     calculation_id="f81d4fae-7dec-11d0-a765-00a0c91e6bf6",
        ...     operand_a="12.5",
        ...     operator="+",
        ...     operand_b="4",
        ... )
        SubmitCalculationCommand(...)
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    calculation_id: UUID
    operand_a: Decimal
    operator: Operator
    operand_b: Decimal

    @field_validator("operand_a", "operand_b", mode="before")
    @classmethod
    def _validate_operand(cls, value: object) -> Decimal:
        """Prüft einen Operanden-String über ``parse_operand`` (nur ``str``)."""
        return parse_operand(value)

    @model_validator(mode="after")
    def _reject_division_by_zero(self) -> "SubmitCalculationCommand":
        """Lehnt eine Division durch null (``/`` und ``operand_b == 0``) ab."""
        if self.operator == "/" and self.operand_b == 0:
            raise ValueError("Division durch Null ist nicht erlaubt.")
        return self
