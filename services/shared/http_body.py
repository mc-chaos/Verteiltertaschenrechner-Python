#!/usr/bin/env python3
# Linting: ruff check services/shared/http_body.py
# Testing: pytest tests/unit/test_backend_soap.py tests/unit/test_calcops_api.py tests/unit/test_frontend_token_exchange.py tests/unit/test_frontend_otlp_workload_token.py
# Frameworks: ruff, pytest
"""Größenbegrenztes Lesen von HTTP-Request-Bodys.

Der Helfer prüft zuerst den ``Content-Length``-Header und liest den Body
anschließend streamend, damit ein übergroßer Request nie vollständig in den
Speicher geladen wird. Die Dienste übersetzen die typisierten Fehler in ihre
jeweilige Antwortform (HTTP-Fehler, SOAP-Fault oder JSON-Fehlerhülle).
"""

from fastapi import Request


class InvalidContentLengthError(Exception):
    """Der ``Content-Length``-Header ist keine gültige Ganzzahl."""


class BodyLimitExceededError(Exception):
    """Der Request-Body überschreitet das erlaubte Byte-Limit.

    Attributes:
        limit: Das überschrittene Limit in Bytes.
    """

    def __init__(self, limit: int) -> None:
        """Speichert das überschrittene Limit für die Fehlermeldung."""
        self.limit = limit
        super().__init__(f"Der Request-Body überschreitet das Limit von {limit} Bytes.")


async def read_limited_body(request: Request, limit: int) -> bytes:
    """Liest den Request-Body und erzwingt ein striktes Byte-Limit.

    Args:
        request: Eingehender Starlette-Request.
        limit: Maximal erlaubte Body-Größe in Bytes.

    Returns:
        Vollständiger Body als Bytes.

    Raises:
        InvalidContentLengthError: Wenn ``Content-Length`` keine Ganzzahl ist.
        BodyLimitExceededError: Wenn der deklarierte oder tatsächliche Body
            das Limit überschreitet.
    """
    declared_length = request.headers.get("content-length")
    if declared_length is not None:
        try:
            declared = int(declared_length)
        except ValueError as exc:
            raise InvalidContentLengthError from exc
        if declared > limit:
            raise BodyLimitExceededError(limit)

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise BodyLimitExceededError(limit)
        chunks.append(chunk)
    return b"".join(chunks)
