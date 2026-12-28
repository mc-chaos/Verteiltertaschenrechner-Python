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

_TRACEPARENT_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$"
)


def current_traceparent() -> str:
    """Liefert den W3C-``traceparent`` des aktiven OTel-Spans.

    Gibt es keinen aktiven Span oder lässt sich sein Kontext nicht als
    W3C-``traceparent`` serialisieren, wird ein leerer String zurückgegeben.

    Returns:
        Der W3C-``traceparent`` im Format
        ``<version>-<trace-id>-<span-id>-<flags>`` oder ``""``, wenn kein
        gültiger aktiver Kontext vorliegt.

    Beispiel:
        >>> traceparent = current_traceparent()
        >>> isinstance(traceparent, str)
        True
    """
    raise NotImplementedError("TASK-57: noch nicht implementiert")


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
    raise NotImplementedError("TASK-57: noch nicht implementiert")
