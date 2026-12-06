#!/usr/bin/env python3
# Linting: ruff check services/backend/config.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Laufzeitkonfiguration des Backend-Service aus Umgebungsvariablen."""

import os

from pydantic import BaseModel, ConfigDict


class BackendSettings(BaseModel):
    """Unveränderliche Verbindungs- und Dienstparameter des Backends.

    Die Standardwerte entsprechen den internen Hostnamen des Podman-Stacks.
    Passwörter bleiben standardmäßig leer, damit keine Secrets im Quellcode
    hinterlegt sind; der Container erhält sie ausschließlich zur Laufzeit.
    """

    model_config = ConfigDict(frozen=True)

    service_name: str = "calculator-backend"
    postgres_host: str = "db"
    postgres_port: int = 5432
    postgres_user: str = "postgres"
    postgres_password: str = ""
    postgres_database: str = "calculator"
    postgres_min_pool_size: int = 1
    postgres_max_pool_size: int = 10
    redis_host: str = "mq"
    redis_port: int = 6379
    redis_password: str = ""
    worker_max_concurrency: int = 16
    worker_max_pending: int = 128
    otlp_grpc_endpoint: str | None = None
    soap_service_url: str = "http://backend:8001/ws/calculator"

    @classmethod
    def from_env(cls) -> "BackendSettings":
        """Liest die Konfiguration aus den Prozess-Umgebungsvariablen.

        Returns:
            Eine neue, validierte Konfigurationsinstanz. Fehlende optionale
            Variablen werden durch die internen Stack-Standardwerte ersetzt.
        """
        otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        return cls(
            service_name=os.environ.get("OTEL_SERVICE_NAME", "calculator-backend"),
            postgres_host=os.environ.get("POSTGRES_HOST", "db"),
            postgres_port=int(os.environ.get("POSTGRES_PORT", "5432")),
            postgres_user=os.environ.get("POSTGRES_USER", "postgres"),
            postgres_password=os.environ.get("POSTGRES_PASSWORD", ""),
            postgres_database=os.environ.get("POSTGRES_DB", "calculator"),
            postgres_min_pool_size=int(os.environ.get("POSTGRES_MIN_POOL_SIZE", "1")),
            postgres_max_pool_size=int(os.environ.get("POSTGRES_MAX_POOL_SIZE", "10")),
            redis_host=os.environ.get("REDIS_HOST", "mq"),
            redis_port=int(os.environ.get("REDIS_PORT", "6379")),
            redis_password=os.environ.get("REDIS_PASSWORD", ""),
            worker_max_concurrency=int(os.environ.get("WORKER_MAX_CONCURRENCY", "16")),
            worker_max_pending=int(os.environ.get("WORKER_MAX_PENDING", "128")),
            otlp_grpc_endpoint=otlp_endpoint or None,
            soap_service_url=os.environ.get(
                "BACKEND_SOAP_SERVICE_URL",
                "http://backend:8001/ws/calculator",
            ),
        )
