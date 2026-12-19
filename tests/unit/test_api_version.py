#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_api_version.py
# Testing: pytest tests/unit/test_api_version.py
# Frameworks: ruff, pytest
"""Unit-Tests für die einheitliche App-Version aller FastAPI-Services.

Frontend, Backend und calcops melden dieselbe Version, nämlich die
Projektversion aus ``pyproject.toml``. Die Version wird im Test über
``tomllib`` gelesen und nicht hartkodiert; die gemeinsame Quelle liegt in
``services/shared/``. Es werden keine Lifespan-Ressourcen, Netzwerke oder
Datenbanken benötigt.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi import FastAPI
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider

from services.backend.app import create_backend_app
from services.backend.config import BackendSettings
from services.calcops.app import create_calcops_app
from services.calcops.config import CalcopsSettings
from services.frontend.app import create_frontend_app
from services.frontend.config import FrontendSettings

_PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _project_version() -> str:
    """Liest die Projektversion aus ``pyproject.toml``."""
    with _PYPROJECT.open("rb") as handle:
        data = tomllib.load(handle)
    return str(data["project"]["version"])


def _frontend_app() -> FastAPI:
    """Baut eine Frontend-App ohne Relay, Export und Instrumentierung."""
    settings = FrontendSettings(
        otlp_client_secret="test-secret",
        enable_grpc_relay=False,
        enable_trace_export=False,
        enable_instrumentation=False,
    )
    return create_frontend_app(
        settings=settings,
        tracer_provider=TracerProvider(),
        meter_provider=MeterProvider(),
        logger_provider=LoggerProvider(),
    )


def _backend_app() -> FastAPI:
    """Baut eine Backend-App ohne Lifespan-Ressourcen."""
    return create_backend_app(
        settings=BackendSettings(),
        tracer_provider=TracerProvider(),
        meter_provider=MeterProvider(),
        logger_provider=LoggerProvider(),
    )


def _calcops_app() -> FastAPI:
    """Baut eine calcops-App mit fester Konfiguration."""
    return create_calcops_app(
        settings=CalcopsSettings(operator="+", service_name="calc-add"),
        tracer_provider=TracerProvider(),
        meter_provider=MeterProvider(),
        logger_provider=LoggerProvider(),
    )


_APP_FACTORIES: dict[str, Callable[[], FastAPI]] = {
    "frontend": _frontend_app,
    "backend": _backend_app,
    "calcops": _calcops_app,
}


@pytest.mark.parametrize("service", sorted(_APP_FACTORIES))
def test_app_version_matches_project_version(service: str) -> None:
    """Jede Service-App meldet die Projektversion aus ``pyproject.toml``."""
    app = _APP_FACTORIES[service]()
    assert app.version == _project_version()


def test_all_services_report_the_same_version() -> None:
    """Alle drei Service-Apps melden untereinander dieselbe Version."""
    versions = {service: _APP_FACTORIES[service]().version for service in _APP_FACTORIES}
    assert set(versions.values()) == {_project_version()}
