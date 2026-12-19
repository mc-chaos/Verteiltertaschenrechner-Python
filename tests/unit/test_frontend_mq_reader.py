#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_mq_reader.py
# Testing: pytest tests/unit/test_frontend_mq_reader.py
# Frameworks: ruff, pytest
"""Unit-Tests für :class:`ResultStreamReader` im Frontend-Service."""

from uuid import UUID, uuid4

import pytest

from services.frontend.mq_reader import (
    BackendComputationError,
    ResultStreamReader,
    ResultTimeoutError,
)


class FakeRedis:
    """Minimaler Redis-Ersatz für ``XREAD`` und ``PING``."""

    def __init__(
        self,
        response: list[tuple[str, list[tuple[str, dict[str, str]]]]] | None = None,
        *,
        ping_ok: bool = True,
    ) -> None:
        """Speichert XREAD-Antwort und Ping-Status."""
        self.response = response
        self.ping_ok = ping_ok
        self.calls: list[dict[str, object]] = []

    async def xread(
        self,
        streams: dict[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> list[tuple[str, list[tuple[str, dict[str, str]]]]] | None:
        """Zeichnet die XREAD-Parameter auf und liefert die Antwort."""
        self.calls.append({"streams": streams, "count": count, "block": block})
        return self.response

    async def ping(self) -> bool:
        """Liefert den konfigurierten Redis-Status."""
        return self.ping_ok


def _ok_payload(calculation_id: UUID) -> dict[str, str]:
    """Erzeugt ein Erfolgs-Payload im Format des Backend-Workers."""
    return {
        "status": "ok",
        "calculation_id": str(calculation_id),
        "operand_a": "12.5",
        "operator": "*",
        "operand_b": "4",
        "result": "50",
        "created_at": "2026-01-01T00:00:00+00:00",
        "traceparent": "",
    }


async def test_result_reader_returns_record_and_uses_block_timeout() -> None:
    """``await_result`` liest den Stream-Key mit BLOCK-Timeout und baut den Datensatz."""
    calculation_id = uuid4()
    key = f"calc:result:{calculation_id}"
    redis = FakeRedis(response=[(key, [("1-0", _ok_payload(calculation_id))])])
    reader = ResultStreamReader(redis)

    entry = await reader.await_result(calculation_id, timeout_ms=777)

    assert entry.calculation_id == calculation_id
    assert entry.result == "50"
    assert redis.calls == [{"streams": {key: "0-0"}, "count": 1, "block": 777}]


async def test_result_reader_maps_error_status_to_backend_error() -> None:
    """``status=error`` wird als ``BackendComputationError`` gemeldet."""
    calculation_id = uuid4()
    key = f"calc:result:{calculation_id}"
    redis = FakeRedis(
        response=[
            (
                key,
                [
                    (
                        "1-0",
                        {
                            "status": "error",
                            "error_code": "INTERNAL_ERROR",
                            "detail": "Berechnung fehlgeschlagen",
                            "traceparent": "",
                        },
                    )
                ],
            )
        ]
    )
    reader = ResultStreamReader(redis)

    with pytest.raises(BackendComputationError, match="Berechnung fehlgeschlagen"):
        await reader.await_result(calculation_id)


async def test_result_reader_maps_invalid_record_fields_to_backend_error() -> None:
    """Ungültige Stream-Felder werden als ``BackendComputationError`` gemeldet."""
    calculation_id = uuid4()
    key = f"calc:result:{calculation_id}"
    payload = _ok_payload(calculation_id)
    payload["calculation_id"] = "keine-uuid"
    redis = FakeRedis(response=[(key, [("1-0", payload)])])
    reader = ResultStreamReader(redis)

    with pytest.raises(BackendComputationError, match="ungültige Berechnungsfelder"):
        await reader.await_result(calculation_id)


async def test_result_reader_empty_response_is_timeout() -> None:
    """Ein leeres XREAD-Ergebnis wird als ``ResultTimeoutError`` gemeldet."""
    redis = FakeRedis(response=None)
    reader = ResultStreamReader(redis)

    with pytest.raises(ResultTimeoutError):
        await reader.await_result(uuid4(), timeout_ms=5)


async def test_result_reader_ping_reports_redis_status() -> None:
    """``ping`` meldet den Redis-Status und schluckt Verbindungsfehler."""
    assert await ResultStreamReader(FakeRedis(ping_ok=True)).ping() is True
    assert await ResultStreamReader(FakeRedis(ping_ok=False)).ping() is False
