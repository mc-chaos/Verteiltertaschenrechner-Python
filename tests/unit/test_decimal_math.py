#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_decimal_math.py
# Testing: pytest tests/unit/test_decimal_math.py
# Frameworks: ruff, pytest

"""Unit-Tests für den Dezimal-Kern (TASK-54): Validierung, Arithmetik und Formatierung."""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import cast

import pytest

from services.shared.decimal_math import (
    Operator,
    compute_result,
    format_decimal_fixed,
    format_utc_timestamp,
    parse_operand,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("12.5", Decimal("12.5")),
        ("-3", Decimal("-3")),
        ("0", Decimal("0")),
        ("0.0000000001", Decimal("0.0000000001")),
        ("1.1234567890", Decimal("1.1234567890")),
        ("1000000000000", Decimal("1000000000000")),
        ("-1000000000000", Decimal("-1000000000000")),
    ],
)
def test_parse_operand_gueltige_strings(raw: str, expected: Decimal) -> None:
    """Gültige Festkomma-Strings werden exakt als Decimal übernommen."""
    assert parse_operand(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "0.12345678901",
        "1000000000000.1",
        "-1000000000001",
        "abc",
        "",
        "1e3",
    ],
)
def test_parse_operand_ungueltige_strings(raw: str) -> None:
    """Nicht endliche, zu präzise, zu große oder fremde Strings werfen ValueError."""
    with pytest.raises(ValueError):
        parse_operand(raw)


@pytest.mark.parametrize(
    "wert",
    [5, 12.5, True, None, Decimal("1"), ["1"]],
    ids=["int", "float", "bool", "none", "decimal", "liste"],
)
def test_parse_operand_nicht_strings(wert: object) -> None:
    """Nur Strings sind erlaubt; jeder andere Typ wirft ValueError."""
    with pytest.raises(ValueError):
        parse_operand(wert)


@pytest.mark.parametrize(
    ("operand_a", "operator", "operand_b", "expected"),
    [
        (Decimal("7"), "+", Decimal("5"), Decimal("12")),
        (Decimal("7"), "-", Decimal("5"), Decimal("2")),
        (Decimal("7"), "*", Decimal("5"), Decimal("35")),
        (Decimal("7"), "/", Decimal("5"), Decimal("1.4")),
    ],
)
def test_compute_result_vier_operatoren(
    operand_a: Decimal, operator: Operator, operand_b: Decimal, expected: Decimal
) -> None:
    """Alle vier Operatoren rechnen exakt mit Decimal."""
    assert compute_result(operand_a, operator, operand_b) == expected


def test_compute_result_dezimal_praezision() -> None:
    """0.1 + 0.2 ist exakt 0.3 (keine Binär-Gleitkomma-Fehler)."""
    assert compute_result(Decimal("0.1"), "+", Decimal("0.2")) == Decimal("0.3")


def test_compute_result_grosses_produkt() -> None:
    """1e12 * 1e12 bleibt exakt und verliert keine Stellen."""
    produkt = compute_result(Decimal("1000000000000"), "*", Decimal("1000000000000"))
    assert produkt == Decimal("1000000000000000000000000")


@pytest.mark.parametrize("null", [Decimal("0"), Decimal("0.00"), Decimal("-0.0")])
def test_compute_result_division_durch_null(null: Decimal) -> None:
    """Division durch null (auch -0) wirft ValueError."""
    with pytest.raises(ValueError):
        compute_result(Decimal("5"), "/", null)


@pytest.mark.parametrize(
    ("operator", "expected"),
    [("+", Decimal("5")), ("-", Decimal("5")), ("*", Decimal("0"))],
)
def test_compute_result_null_als_zweiter_operand(operator: Operator, expected: Decimal) -> None:
    """Null ist bei +, - und * als zweiter Operand erlaubt."""
    assert compute_result(Decimal("5"), operator, Decimal("0")) == expected


def test_compute_result_null_als_dividend() -> None:
    """0 / 5 ist erlaubt und liefert 0."""
    assert compute_result(Decimal("0"), "/", Decimal("5")) == Decimal("0")


def test_compute_result_unbekannter_operator() -> None:
    """Ein unbekannter Operator wirft ValueError."""
    with pytest.raises(ValueError):
        compute_result(Decimal("1"), cast(Operator, "%"), Decimal("1"))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("0.3000", "0.3"),
        ("-0.00", "0"),
        ("100.000", "100"),
        ("-12.5000000000", "-12.5"),
        ("0.0000000001", "0.0000000001"),
        ("10.99999999995", "11"),
    ],
)
def test_format_decimal_fixed(raw: str, expected: str) -> None:
    """Festkomma ohne Nachkomma-Nullen, ROUND_HALF_UP, -0 wird zu 0."""
    assert format_decimal_fixed(Decimal(raw)) == expected


def test_format_decimal_fixed_grosses_produkt_ohne_exponent() -> None:
    """Große Produkte erscheinen ohne wissenschaftliche Notation."""
    produkt = Decimal("1000000000000") * Decimal("1000000000000")
    assert format_decimal_fixed(produkt) == "1000000000000000000000000"


def test_format_decimal_fixed_ein_drittel() -> None:
    """1 / 3 wird auf 10 Nachkommastellen quantisiert."""
    ergebnis = compute_result(Decimal("1"), "/", Decimal("3"))
    assert format_decimal_fixed(ergebnis) == "0.3333333333"


@pytest.mark.parametrize(
    ("zeitpunkt", "expected"),
    [
        (
            datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone(timedelta(hours=2))),
            "2026-12-09T10:00:00Z",
        ),
        (datetime(2026, 12, 9, 10, 0, 0), "2026-12-09T10:00:00Z"),
        (datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC), "2026-12-09T10:00:00Z"),
    ],
    ids=["aware-plus-02", "naiv-als-utc", "utc-aware"],
)
def test_format_utc_timestamp(zeitpunkt: datetime, expected: str) -> None:
    """Zeitstempel werden als UTC-ISO-8601 mit Z-Suffix ausgegeben."""
    assert format_utc_timestamp(zeitpunkt) == expected
