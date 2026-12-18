#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_otel_tls.py
# Testing: pytest tests/unit/test_frontend_otel_tls.py
# Frameworks: ruff, pytest
"""RED-Tests für TLS am OTLP/HTTP-Pfad des Frontend-BFF.

Vertrag, den die Implementierung erfüllen muss:

* ``FrontendSettings.otlp_ca_cert_file: str | None`` wird aus
  ``OTLP_CA_CERT_FILE`` gelesen; leere Werte gelten wie nicht gesetzt.
* ``services.frontend.otel_gateway.build_otel_http_client(*, timeout,
  ca_cert_file=None)`` erzeugt den HTTPX-Client des OTel-Gateways und übergibt
  bei gesetzter CA ``verify=<Pfad>``, sonst den HTTPX-Default (``verify=True``).
* Die OTLP/HTTP-Exporte laufen standardmäßig über HTTPS; Health (13133) und
  Selbstmetriken (8888) bleiben HTTP.

Es gibt keine Netzwerkaufrufe: Clients werden erzeugt, aber nie verbunden.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from services.frontend import otel_gateway
from services.frontend.config import FrontendSettings

_OTLP_ENV_VARS = (
    "OTEL_TRACES_URL",
    "OTEL_METRICS_EXPORT_URL",
    "OTEL_LOGS_EXPORT_URL",
    "OTEL_HEALTH_URL",
    "OTEL_METRICS_URL",
    "OTLP_CA_CERT_FILE",
)


def _clear_otlp_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Entfernt OTLP-Variablen, damit die Defaults wirklich getestet werden."""
    for name in _OTLP_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def _record_client_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> list[dict[str, Any]]:
    """Ersetzt ``httpx.AsyncClient`` im Gateway-Modul und protokolliert die Argumente."""
    calls: list[dict[str, Any]] = []

    class RecordingClient:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    def fake_client(**kwargs: Any) -> RecordingClient:
        calls.append(kwargs)
        return RecordingClient(**kwargs)

    monkeypatch.setattr(otel_gateway.httpx, "AsyncClient", fake_client)
    return calls


def test_otlp_http_export_urls_default_to_https(monkeypatch: pytest.MonkeyPatch) -> None:
    """Traces, Metriken und Logs gehen standardmäßig per TLS an Port 4318."""
    _clear_otlp_env(monkeypatch)

    settings = FrontendSettings.from_env()

    assert settings.otel_traces_url == "https://otel-collector:4318/v1/traces"
    assert settings.otel_metrics_export_url == "https://otel-collector:4318/v1/metrics"
    assert settings.otel_logs_export_url == "https://otel-collector:4318/v1/logs"


def test_collector_health_and_self_metrics_stay_plain_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Health (13133) und Collector-Metriken (8888) bleiben ohne TLS."""
    _clear_otlp_env(monkeypatch)

    settings = FrontendSettings.from_env()

    assert settings.otel_health_url == "http://otel-collector:13133/"
    assert settings.otel_metrics_url == "http://otel-collector:8888/metrics"


def test_from_env_reads_otlp_ca_cert_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Eine gesetzte CA-Datei landet unverändert in den Einstellungen."""
    _clear_otlp_env(monkeypatch)
    monkeypatch.setenv("OTLP_CA_CERT_FILE", "/run/secrets/otlp-ca.pem")

    settings = FrontendSettings.from_env()

    assert settings.otlp_ca_cert_file == "/run/secrets/otlp-ca.pem"


def test_from_env_treats_empty_otlp_ca_cert_file_as_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein leerer Wert bedeutet: keine eigene CA konfiguriert."""
    _clear_otlp_env(monkeypatch)
    monkeypatch.setenv("OTLP_CA_CERT_FILE", "")

    settings = FrontendSettings.from_env()

    assert settings.otlp_ca_cert_file is None


def test_build_otel_http_client_passes_ca_file_as_verify(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Mit CA-Datei wird ``verify=<Pfad>`` an den HTTPX-Client übergeben."""
    ca_file = tmp_path / "collector-ca.pem"
    calls = _record_client_construction(monkeypatch)

    otel_gateway.build_otel_http_client(timeout=7.5, ca_cert_file=str(ca_file))

    assert calls == [{"timeout": 7.5, "verify": str(ca_file)}]


def test_build_otel_http_client_without_ca_keeps_default_verification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne CA-Datei bleibt der HTTPX-Default (``verify=True``) erhalten."""
    calls = _record_client_construction(monkeypatch)

    otel_gateway.build_otel_http_client(timeout=5.0)

    assert len(calls) == 1
    assert calls[0]["timeout"] == 5.0
    assert calls[0].get("verify", True) is True


async def test_build_otel_http_client_without_ca_is_usable() -> None:
    """Der Client ohne CA lässt sich erzeugen und sauber schließen (kein Absturz)."""
    client = otel_gateway.build_otel_http_client(timeout=5.0)
    try:
        assert isinstance(client, httpx.AsyncClient)
    finally:
        await client.aclose()
