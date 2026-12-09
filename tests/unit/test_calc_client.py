#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_calc_client.py
# Testing: pytest tests/unit/test_calc_client.py
# Frameworks: ruff, pytest
"""Unit-Tests für den HTTP-Dispatch-Client und die calcops-Konfiguration.

Die Tests injizieren einen ``httpx.MockTransport``, damit kein Netzwerk und
kein laufender calcops-Service benötigt werden. Zeitbudget und Backoff werden
als Invarianten über die tatsächlich konfigurierten Werte geprüft, ohne echte
Wartezeit zu verbrauchen.
"""

import asyncio
import json
from typing import cast

import httpx
import pytest
import services.backend.calc_client as calc_client_module
from pydantic import ValidationError
from services.backend.calc_client import CalculationUnavailableError, HttpCalculationClient

from services.backend.config import BackendSettings
from services.shared.models import Operator

_ENDPOINTS: dict[Operator, str] = {
    "+": "http://calc-add:8002/compute",
    "-": "http://calc-sub:8002/compute",
    "*": "http://calc-mul:8002/compute",
    "/": "http://calc-div:8002/compute",
}


def test_unavailable_error_is_runtime_error() -> None:
    """``CalculationUnavailableError`` ist ein ``RuntimeError``."""
    assert issubclass(CalculationUnavailableError, RuntimeError)


@pytest.mark.parametrize(
    ("operator", "expected_url"),
    [
        ("+", "http://calc-add:8002/compute"),
        ("-", "http://calc-sub:8002/compute"),
        ("*", "http://calc-mul:8002/compute"),
        ("/", "http://calc-div:8002/compute"),
    ],
)
async def test_compute_routes_each_operator_to_matching_endpoint(
    operator: str, expected_url: str
) -> None:
    """Jeder Operator landet an der richtigen URL mit exakt zwei Operanden-Feldern."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"result": "42"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS)
        result = await client.compute(cast(Operator, operator), "12.5", "4")

    assert result == "42"
    assert len(seen) == 1
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == expected_url
    assert json.loads(request.content) == {"operand_a": "12.5", "operand_b": "4"}


async def test_compute_sends_small_operand_as_fixed_point_without_exponent() -> None:
    """Ein Operand wie ``0.0000000001`` wird ohne Exponent als Festkomma-String gesendet."""
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"result": "0.0000000002"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS)
        result = await client.compute("+", "0.0000000001", "0.0000000001")

    assert result == "0.0000000002"
    body = json.loads(seen[0].content)
    assert body == {"operand_a": "0.0000000001", "operand_b": "0.0000000001"}
    assert "e" not in body["operand_a"].lower()
    assert "e" not in body["operand_b"].lower()


async def test_compute_retries_transport_errors_and_raises_after_three_attempts() -> None:
    """Transportfehler werden wiederholt; nach drei Versuchen folgt der Fehler."""
    attempts: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        raise httpx.ConnectError("Verbindung fehlgeschlagen", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS, max_attempts=3)
        with pytest.raises(CalculationUnavailableError):
            await client.compute("+", "1", "2")

    assert len(attempts) == 3


async def test_compute_retries_http_5xx_and_raises_after_three_attempts() -> None:
    """HTTP-5xx-Antworten werden wiederholt; nach drei Versuchen folgt der Fehler."""
    attempts: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        return httpx.Response(503, json={"error": {"code": "UNAVAILABLE", "detail": "x"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS, max_attempts=3)
        with pytest.raises(CalculationUnavailableError):
            await client.compute("+", "1", "2")

    assert len(attempts) == 3


async def test_compute_does_not_retry_http_4xx() -> None:
    """Eine 4xx-Antwort wird nicht wiederholt und sofort als Fehler abgebildet."""
    attempts: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        return httpx.Response(422, json={"error": {"code": "INVALID_INPUT", "detail": "ungültig"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS, max_attempts=3)
        with pytest.raises(CalculationUnavailableError):
            await client.compute("+", "1", "2")

    assert len(attempts) == 1


async def test_compute_with_single_attempt_has_no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bei ``max_attempts == 1`` gibt es genau einen Versuch und keinen Backoff."""
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    attempts: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        raise httpx.ConnectError("Verbindung fehlgeschlagen", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS, max_attempts=1)
        with pytest.raises(CalculationUnavailableError):
            await client.compute("+", "1", "2")

    assert len(attempts) == 1
    assert sleeps == []


async def test_compute_hanging_transport_hits_hard_cap_and_raises() -> None:
    """Ein hängender Transport wird pro Versuch hart begrenzt und endet im Fehler."""
    attempts: list[httpx.Request] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(request)
        await asyncio.sleep(30)
        return httpx.Response(200, json={"result": "1"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS, max_attempts=3)
        with pytest.raises(CalculationUnavailableError):
            await client.compute("+", "1", "2")

    assert len(attempts) == 3


async def test_time_budget_with_three_attempts_stays_under_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Versuchsdauer plus Backoff bleibt bei drei Versuchen unter 4,5 s (ohne Wartezeit)."""
    backoffs: list[float] = []

    async def fake_sleep(delay: float) -> None:
        backoffs.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    caps: list[float] = []
    real_timeout = asyncio.timeout

    def recording_timeout(delay: float) -> asyncio.Timeout:
        caps.append(delay)
        return real_timeout(delay)

    monkeypatch.setattr(asyncio, "timeout", recording_timeout)
    if hasattr(calc_client_module, "timeout"):
        monkeypatch.setattr(calc_client_module, "timeout", recording_timeout)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Verbindung fehlgeschlagen", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS, max_attempts=3)
        with pytest.raises(CalculationUnavailableError):
            await client.compute("+", "1", "2")

    assert len(caps) == 3
    assert backoffs == [0.15, 0.4]
    per_attempt = max(caps)
    total = 3 * per_attempt + sum(backoffs)
    assert total <= 4.5


def test_backend_settings_default_calc_service_urls() -> None:
    """Die vier calcops-URLs und die Versuchszahl haben die spezifizierten Defaults."""
    settings = BackendSettings()
    assert settings.calc_service_add_url == "http://calc-add:8002/compute"
    assert settings.calc_service_sub_url == "http://calc-sub:8002/compute"
    assert settings.calc_service_mul_url == "http://calc-mul:8002/compute"
    assert settings.calc_service_div_url == "http://calc-div:8002/compute"
    assert settings.calc_client_max_attempts == 3


def test_from_env_uses_default_attempts_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne gesetzte Variable nutzt ``from_env`` den Default von drei Versuchen."""
    monkeypatch.delenv("CALC_CLIENT_MAX_ATTEMPTS", raising=False)
    settings = BackendSettings.from_env()
    assert settings.calc_client_max_attempts == 3


@pytest.mark.parametrize("value", ["1", "2", "3"])
def test_from_env_accepts_attempts_in_range(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """Die erlaubten Werte 1 bis 3 werden unverändert übernommen."""
    monkeypatch.setenv("CALC_CLIENT_MAX_ATTEMPTS", value)
    settings = BackendSettings.from_env()
    assert settings.calc_client_max_attempts == int(value)


@pytest.mark.parametrize("value", ["0", "4", "-1", "100", "abc", "2.5"])
def test_from_env_aborts_on_invalid_attempts(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """Nicht ganzzahlige oder außerhalb 1 bis 3 liegende Werte brechen den Start ab."""
    monkeypatch.setenv("CALC_CLIENT_MAX_ATTEMPTS", value)
    with pytest.raises((ValueError, ValidationError)) as excinfo:
        BackendSettings.from_env()
    assert "CALC_CLIENT_MAX_ATTEMPTS" in str(excinfo.value)


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
