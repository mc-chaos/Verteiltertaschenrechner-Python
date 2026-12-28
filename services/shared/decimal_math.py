#!/usr/bin/env python3
# Linting: ruff check services/shared/decimal_math.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Dezimal-Arithmetik, Operandenvalidierung und Ergebnisformatierung.

Dieses Modul ist der gemeinsame Kern für Frontend, Backend und die
calcops-Services. Es stellt sicher, dass Validierung, Berechnung und
Formatierung überall identisch sind (``0.1 + 0.2 == 0.3``).
"""

import re
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Literal

type Operator = Literal["+", "-", "*", "/"]

_FIXED_QUANTUM = Decimal("0.0000000001")
_CONTEXT_PRECISION = 60
_OPERAND_MAX_MAGNITUDE = Decimal("1e12")
_OPERAND_MAX_FRACTIONAL_DIGITS = 10
_OPERAND_PATTERN = re.compile(r"[+-]?\d+(?:\.\d+)?")


def parse_operand(value: object) -> Decimal:
    """Validiert einen Operanden-String und liefert ihn als ``Decimal``.

    Args:
        value: Der zu validierende Wert. Erlaubt ist ausschließlich ein
            ``str`` mit einer endlichen Dezimalzahl in Festkommaschreibweise
            (kein Exponent), höchstens 10 Nachkommastellen und einem Betrag
            kleiner oder gleich ``1e12``.

    Returns:
        Der validierte Wert als ``Decimal``.

    Raises:
        ValueError: Wenn ``value`` kein ``str`` ist, keine endliche
            Dezimalzahl darstellt (``NaN``/``Inf``), mehr als 10
            Nachkommastellen besitzt oder den Bereich ``[-1e12, 1e12]``
            verlässt.

    Beispiel:
        >>> parse_operand("12.5")
        Decimal('12.5')
    """
    if not isinstance(value, str):
        raise ValueError("Der Operand muss ein String sein.")
    raw = value.strip()
    if _OPERAND_PATTERN.fullmatch(raw) is None:
        raise ValueError("Der Operand ist keine gültige Festkommazahl.")
    parsed = Decimal(raw)
    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -_OPERAND_MAX_FRACTIONAL_DIGITS:
        raise ValueError("Maximal 10 Nachkommastellen sind erlaubt.")
    if abs(parsed) > _OPERAND_MAX_MAGNITUDE:
        raise ValueError("Der Betrag darf 1e12 nicht überschreiten.")
    return parsed


def compute_result(operand_a: Decimal, operator: Operator, operand_b: Decimal) -> Decimal:
    """Berechnet ``operand_a <operator> operand_b`` mit hoher Präzision.

    Args:
        operand_a: Erster Operand.
        operator: Einer der Operatoren ``+``, ``-``, ``*`` oder ``/``.
        operand_b: Zweiter Operand.

    Returns:
        Das Ergebnis als ``Decimal``.

    Raises:
        ValueError: Bei unbekanntem Operator oder bei Division durch null
            (``operator == "/"`` und ``operand_b == 0``, einschließlich
            ``-0``).

    Beispiel:
        >>> compute_result(Decimal("0.1"), "+", Decimal("0.2"))
        Decimal('0.3')
    """
    with localcontext() as context:
        context.prec = _CONTEXT_PRECISION
        if operator == "+":
            return operand_a + operand_b
        if operator == "-":
            return operand_a - operand_b
        if operator == "*":
            return operand_a * operand_b
        if operator == "/":
            if operand_b == 0:
                raise ValueError("Division durch Null ist nicht erlaubt.")
            return operand_a / operand_b
    raise ValueError(f"Unbekannter Operator: {operator!r}")


def format_decimal_fixed(value: Decimal) -> str:
    """Formatiert ein ``Decimal`` als Festkomma-String ohne Nachkomma-Nullen.

    Args:
        value: Der zu formatierende Wert.

    Returns:
        Der Wert quantisiert auf höchstens 10 Nachkommastellen
        (``ROUND_HALF_UP``), in Festkomma-Notation ohne nachgestellte
        Nachkomma-Nullen und ohne wissenschaftliche Notation. ``-0`` wird zu
        ``"0"`` normalisiert.

    Beispiel:
        >>> format_decimal_fixed(Decimal("-0.000"))
        '0'
    """
    with localcontext() as context:
        context.prec = _CONTEXT_PRECISION
        quantized = value.quantize(_FIXED_QUANTUM, rounding=ROUND_HALF_UP)
    if quantized.is_zero():
        return "0"
    formatted = format(quantized, "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted


def format_utc_timestamp(value: datetime) -> str:
    """Formatiert einen Zeitstempel als UTC-ISO-8601 mit ``Z``-Suffix.

    Args:
        value: Der zu formatierende Zeitstempel. Naive Werte werden als UTC
            interpretiert, bewusste Werte nach UTC konvertiert.

    Returns:
        Der Zeitstempel in UTC im ISO-8601-Format mit ``Z`` als Zeitzonenangabe.

    Beispiel:
        >>> format_utc_timestamp(datetime(2026, 12, 9, 10, 0, 0))
        '2026-12-09T10:00:00Z'
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
