#!/usr/bin/env python3
# Linting: ruff check services/shared/decimal_math.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""Decimal-Arithmetik, Festkommaformatierung und UTC-Zeitstempel."""

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

from services.shared.models import Operator

_FIXED_QUANTUM = Decimal("0.0000000001")
_CONTEXT_PRECISION = 60


def compute_result(operand_a: Decimal, operator: Operator, operand_b: Decimal) -> Decimal:
    """Berechnet das Ergebnis einer Grundrechenart mit hoher Präzision.

    Args:
        operand_a: Erster Operand.
        operator: Einer der Operatoren ``+``, ``-``, ``*`` oder ``/``.
        operand_b: Zweiter Operand.

    Returns:
        Das ungerundete Berechnungsergebnis als ``Decimal``.

    Raises:
        ValueError: Bei einem unbekannten Operator oder Division durch Null.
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
                raise ValueError("Null ist als Divisor nicht erlaubt.")
            return operand_a / operand_b
        raise ValueError(f"Unbekannter Operator: {operator!r}")


def format_decimal_fixed(value: Decimal) -> str:
    """Formatiert einen Dezimalwert als Festkommazahl ohne Endnullen.

    Der Wert wird auf zehn Nachkommastellen mit ``ROUND_HALF_UP`` quantisiert.
    Negative Null wird als ``"0"`` ausgegeben; wissenschaftliche Notation wird
    nie erzeugt.

    Args:
        value: Zu formatierender Dezimalwert.

    Returns:
        Festkomma-Repräsentation ohne überflüssige Endnullen und ohne ``.``
        am Ende.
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
    """Formatiert einen Zeitstempel als UTC-ISO-8601-String mit ``Z``-Suffix.

    Diese Funktion ist die einzige Formatierungsquelle für ``created_at``, damit
    ``POST /api/calculate`` und ``GET /api/history`` bitidentische Strings
    liefern.

    Args:
        value: Zeitstempel aus der Datenbank, naiv oder zeitzonenbehaftet.

    Returns:
        ISO-8601-Darstellung in UTC, z. B. ``2026-12-06T12:00:00Z``.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


_OPERAND_MAX_MAGNITUDE = Decimal("1e12")
_OPERAND_MAX_FRACTIONAL_DIGITS = 10


def parse_operand(value: object) -> Decimal:
    """Validiert einen Operanden-String und liefert ihn als ``Decimal``.

    Akzeptiert werden ausschließlich Strings in Festkommaschreibweise mit einer
    endlichen Dezimalzahl, höchstens zehn Nachkommastellen und einem Betrag von
    höchstens ``1e12``.

    Args:
        value: Der zu prüfende Operand.

    Returns:
        Der geparste Dezimalwert.

    Raises:
        ValueError: Wenn der Wert kein String, keine endliche Dezimalzahl, zu
            präzise oder betragsmäßig zu groß ist.
    """
    if not isinstance(value, str):
        raise ValueError("Der Operand muss ein String sein.")
    try:
        parsed = Decimal(value.strip())
    except InvalidOperation as exc:
        raise ValueError("Der Operand ist keine gültige Dezimalzahl.") from exc
    if not parsed.is_finite():
        raise ValueError("Nur endliche Dezimalzahlen sind erlaubt (kein NaN oder Infinity).")
    exponent = parsed.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -_OPERAND_MAX_FRACTIONAL_DIGITS:
        raise ValueError("Maximal 10 Nachkommastellen sind erlaubt.")
    if abs(parsed) > _OPERAND_MAX_MAGNITUDE:
        raise ValueError("Der Betrag darf 1e12 nicht überschreiten.")
    return parsed
