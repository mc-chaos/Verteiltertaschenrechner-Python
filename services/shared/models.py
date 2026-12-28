#!/usr/bin/env python3
# Linting: ruff check services/shared/models.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Typisiertes Pydantic-Modell für den gRPC-Berechnungsauftrag.

Dieses Modul deklariert ``SubmitCalculationCommand`` als RED-fähiges Gerüst
für TASK-56: Die Klasse ist importierbar und konstruierbar deklariert, jede
Instanziierung scheitert jedoch zunächst mit ``NotImplementedError``, bis die
Validierung implementiert ist.
"""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from services.shared.decimal_math import Operator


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

    @field_validator("calculation_id", mode="before")
    @classmethod
    def _validate_calculation_id(cls, value: object) -> UUID:
        """Prüft, dass ``calculation_id`` eine gültige UUID ist."""
        raise NotImplementedError("TASK-56: noch nicht implementiert")

    @field_validator("operand_a", "operand_b", mode="before")
    @classmethod
    def _validate_operand(cls, value: object) -> Decimal:
        """Prüft einen Operanden-String über ``parse_operand``."""
        raise NotImplementedError("TASK-56: noch nicht implementiert")

    @field_validator("operator", mode="before")
    @classmethod
    def _validate_operator(cls, value: object) -> Operator:
        """Prüft, dass ``operator`` einer der Werte ``+``, ``-``, ``*``, ``/`` ist."""
        raise NotImplementedError("TASK-56: noch nicht implementiert")

    @model_validator(mode="after")
    def _reject_division_by_zero(self) -> "SubmitCalculationCommand":
        """Lehnt eine Division durch null (``/`` und ``operand_b == 0``) ab."""
        raise NotImplementedError("TASK-56: noch nicht implementiert")
