#!/usr/bin/env python3
# Linting: ruff check services/shared/otel.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, opentelemetry

"""OpenTelemetry-Hilfen: aktiver Trace-Kontext und SQLCommenter-Korrelation.

Das Modul liefert den W3C-``traceparent`` des aktiven OTel-Spans und ergänzt
SQL-Abfragen um einen SQLCommenter-Kommentar, damit ``pg_otel`` die
PostgreSQL-Spans der aufrufenden Anwendung zuordnen kann
([Observability](../../docs/observability.md)).
"""

from __future__ import annotations

import re
from typing import Final

from opentelemetry import trace

_TRACEPARENT_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$"
)


def current_traceparent() -> str:
    """Liefert den W3C-``traceparent`` des aktiven OTel-Spans.

    Gibt es keinen aktiven Span oder lässt sich sein Kontext nicht als
    gültiger W3C-``traceparent`` serialisieren, wird ein leerer String
    zurückgegeben.

    Returns:
        Der W3C-``traceparent`` im Format
        ``<version>-<trace-id>-<span-id>-<flags>`` oder ``""``, wenn kein
        gültiger aktiver Kontext vorliegt.

    Beispiel:
        >>> traceparent = current_traceparent()
        >>> isinstance(traceparent, str)
        True
    """
    span_context = trace.get_current_span().get_span_context()
    if not span_context.is_valid:
        return ""
    traceparent = (
        f"00-{span_context.trace_id:032x}-{span_context.span_id:016x}-"
        f"{int(span_context.trace_flags):02x}"
    )
    if _TRACEPARENT_PATTERN.fullmatch(traceparent) is None:
        return ""
    return traceparent


def sql_with_traceparent(sql: str, traceparent: str | None = None) -> str:
    """Stellt einer SQL-Abfrage einen SQLCommenter-``traceparent`` voran.

    Bei einem gültigen ``traceparent`` wird der Kommentar
    ``/*traceparent='<wert>*/ `` dem ``sql``-String vorangestellt; andernfalls
    bleibt die Abfrage unverändert. Wird ``traceparent`` nicht übergeben, wird
    ``current_traceparent()`` verwendet.

    Args:
        sql: Die SQL-Abfrage, die um den Kommentar ergänzt werden soll.
        traceparent: Ein optionaler W3C-``traceparent``; ``None`` bedeutet,
            dass der aktive Trace-Kontext verwendet wird.

    Returns:
        Die Abfrage mit vorangestelltem SQLCommenter-Kommentar oder unverändert,
        wenn kein gültiger ``traceparent`` vorliegt.

    Beispiel:
        >>> sql_with_traceparent(
        ...     "SELECT 1",
        ...     "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        ... )
        "/*traceparent='00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01'*/ SELECT 1"
    """
    effective = current_traceparent() if traceparent is None else traceparent
    if _TRACEPARENT_PATTERN.fullmatch(effective) is None:
        return sql
    return f"/*traceparent='{effective}'*/ {sql}"
