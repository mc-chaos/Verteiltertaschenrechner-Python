#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_decimal_math.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""Unit-Tests für die Decimal-Arithmetik und die Eingabevalidierung."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from services.shared.decimal_math import (
    compute_result,
    format_decimal_fixed,
    format_utc_timestamp,
)
from services.shared.models import (
    CalculateApiRequest,
    CalculationRecord,
    SubmitCalculationCommand,
)


def test_decimal_precision_and_fixed_formatting() -> None:
    """0.1 + 0.2 ergibt mit Decimal exakt 0.3 und wird fest formatiert."""
    req = CalculateApiRequest(operand_a="0.1", operator="+", operand_b="0.2")
    res = compute_result(req.operand_a, req.operator, req.operand_b)
    assert format_decimal_fixed(res) == "0.3"
    assert format_decimal_fixed(Decimal("100.000")) == "100"


def test_negative_zero_divisor_rejected_and_zero_result_unsigned() -> None:
    """Ein negativer Null-Divisor wird abgelehnt, Null-Ergebnisse bleiben vorzeichenlos."""
    with pytest.raises(ValidationError, match="Null"):
        CalculateApiRequest(operand_a="5", operator="/", operand_b="-0.00")
    ok = CalculateApiRequest(operand_a="0", operator="/", operand_b="5")
    assert format_decimal_fixed(compute_result(ok.operand_a, ok.operator, ok.operand_b)) == "0"
    assert format_decimal_fixed(compute_result(Decimal("0"), "*", Decimal("-5"))) == "0"


def test_format_utc_timestamp_normalizes_to_z_suffix() -> None:
    """Die gemeinsame Zeitstempel-Helferfunktion liefert immer das ``Z``-Suffix."""
    aware = datetime(2026, 12, 6, 14, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    naive = datetime(2026, 12, 6, 12, 0, 0)
    utc_aware = datetime(2026, 12, 6, 12, 0, 0, tzinfo=UTC)

    assert format_utc_timestamp(aware) == "2026-12-06T12:00:00Z"
    assert format_utc_timestamp(naive) == "2026-12-06T12:00:00Z"
    assert format_utc_timestamp(utc_aware) == "2026-12-06T12:00:00Z"


def test_more_than_10_decimal_places_rejected() -> None:
    """Mehr als zehn Nachkommastellen werden bereits bei der Validierung abgelehnt."""
    with pytest.raises(ValidationError):
        CalculateApiRequest(operand_a="0.12345678901", operator="+", operand_b="1")


def test_exactly_ten_decimal_places_accepted() -> None:
    """Genau zehn Nachkommastellen sind zulässig."""
    req = CalculateApiRequest(operand_a="1.1234567890", operator="+", operand_b="0")
    assert req.operand_a == Decimal("1.1234567890")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.3000", "0.3"),
        ("-0.00", "0"),
        ("100.000", "100"),
        ("-12.5000000000", "-12.5"),
        ("0.0000000001", "0.0000000001"),
        ("10.99999999995", "11"),
    ],
)
def test_format_decimal_fixed_cases(value: str, expected: str) -> None:
    """Die Festkommaformatierung entfernt Endnullen und rundet HALF_UP."""
    assert format_decimal_fixed(Decimal(value)) == expected


def test_format_decimal_fixed_never_uses_scientific_notation() -> None:
    """Große Produkte werden als vollständige Festkommazahl ausgegeben."""
    result = compute_result(Decimal("1000000000000"), "*", Decimal("1000000000000"))
    formatted = format_decimal_fixed(result)
    assert formatted == "1000000000000000000000000"
    assert "E" not in formatted


def test_float_and_int_inputs_are_accepted() -> None:
    """JSON-Zahlen und Ganzzahlen werden über ihre Dezimaldarstellung konvertiert."""
    req = CalculateApiRequest(operand_a=12.5, operator="*", operand_b=4)
    assert req.operand_a == Decimal("12.5")
    assert req.operand_b == Decimal("4")
    assert format_decimal_fixed(compute_result(req.operand_a, req.operator, req.operand_b)) == "50"


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_values_rejected(value: str) -> None:
    """NaN und unendliche Werte werden mit deutscher Fehlermeldung abgelehnt."""
    with pytest.raises(ValidationError, match="endlich"):
        CalculateApiRequest(operand_a=value, operator="+", operand_b="1")


@pytest.mark.parametrize("value", ["1000000000000.1", "-1000000000000.1"])
def test_values_outside_allowed_magnitude_rejected(value: str) -> None:
    """Beträge oberhalb von 1e12 werden abgelehnt."""
    with pytest.raises(ValidationError, match="1e12"):
        CalculateApiRequest(operand_a=value, operator="+", operand_b="1")


def test_boundary_magnitude_accepted() -> None:
    """Exakt 1e12 bleibt als Randwert zulässig."""
    req = CalculateApiRequest(operand_a="1000000000000", operator="+", operand_b="-1000000000000")
    assert format_decimal_fixed(compute_result(req.operand_a, req.operator, req.operand_b)) == "0"


def test_all_operators_compute_expected_results() -> None:
    """Alle vier Operatoren liefern das erwartete Ergebnis."""
    assert compute_result(Decimal("7"), "+", Decimal("5")) == Decimal("12")
    assert compute_result(Decimal("7"), "-", Decimal("5")) == Decimal("2")
    assert compute_result(Decimal("7"), "*", Decimal("5")) == Decimal("35")
    assert compute_result(Decimal("7"), "/", Decimal("5")) == Decimal("1.4")


def test_submit_command_rejects_zero_divisor() -> None:
    """Auch der SOAP-Befehl validiert Division durch Null."""
    with pytest.raises(ValidationError, match="Null"):
        SubmitCalculationCommand(
            calculation_id="550e8400-e29b-41d4-a716-446655440000",
            operand_a="1",
            operator="/",
            operand_b="0",
        )


def test_calculation_record_uses_string_fields() -> None:
    """Der Persistenz-Datensatz speichert Operanden und Ergebnis als Strings."""
    record = CalculationRecord(
        calculation_id="550e8400-e29b-41d4-a716-446655440000",
        operand_a="12.5",
        operator="*",
        operand_b="4",
        result="50",
        created_at="2026-12-06T12:00:00+00:00",
    )
    assert record.result == "50"
    assert record.operand_a == "12.5"
