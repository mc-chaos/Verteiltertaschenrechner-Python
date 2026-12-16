#!/usr/bin/env python3
# Linting: ruff check services/backend/config.py
# Testing: pytest tests/unit/test_backend_soap.py
# Frameworks: ruff, pytest
"""Laufzeitkonfiguration des Backend-Service aus Umgebungsvariablen."""

import os

from pydantic import BaseModel, ConfigDict, Field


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
    auth_jwks_url: str = "http://frontend:8000/auth/jwks"
    auth_issuer: str = "http://frontend:8000"
    otlp_grpc_endpoint: str | None = None
    soap_service_url: str = "http://backend:8001/ws/calculator"
    calc_service_add_url: str = "http://calc-add:8002/compute"
    calc_service_sub_url: str = "http://calc-sub:8002/compute"
    calc_service_mul_url: str = "http://calc-mul:8002/compute"
    calc_service_div_url: str = "http://calc-div:8002/compute"
    calc_client_max_attempts: int = Field(default=3, ge=1, le=3)

    @classmethod
    def from_env(cls) -> "BackendSettings":
        """Liest die Konfiguration aus den Prozess-Umgebungsvariablen.

        Returns:
            Eine neue, validierte Konfigurationsinstanz. Fehlende optionale
            Variablen werden durch die internen Stack-Standardwerte ersetzt.

        Raises:
            ValueError: Wenn ``CALC_CLIENT_MAX_ATTEMPTS`` nicht ganzzahlig ist
                oder außerhalb des erlaubten Bereichs von 1 bis 3 liegt.
        """
        otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        attempts_raw = os.environ.get("CALC_CLIENT_MAX_ATTEMPTS", "3").strip()
        try:
            calc_client_max_attempts = int(attempts_raw)
        except ValueError as exc:
            raise ValueError(
                "CALC_CLIENT_MAX_ATTEMPTS muss eine Ganzzahl von 1 bis 3 sein."
            ) from exc
        if calc_client_max_attempts < 1 or calc_client_max_attempts > 3:
            raise ValueError("CALC_CLIENT_MAX_ATTEMPTS muss eine Ganzzahl von 1 bis 3 sein.")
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
            auth_jwks_url=os.environ.get(
                "AUTH_JWKS_URL",
                "http://frontend:8000/auth/jwks",
            ),
            auth_issuer=os.environ.get("AUTH_ISSUER", "http://frontend:8000"),
            otlp_grpc_endpoint=otlp_endpoint or None,
            soap_service_url=os.environ.get(
                "BACKEND_SOAP_SERVICE_URL",
                "http://backend:8001/ws/calculator",
            ),
            calc_service_add_url=os.environ.get(
                "CALC_SERVICE_ADD_URL",
                "http://calc-add:8002/compute",
            ),
            calc_service_sub_url=os.environ.get(
                "CALC_SERVICE_SUB_URL",
                "http://calc-sub:8002/compute",
            ),
            calc_service_mul_url=os.environ.get(
                "CALC_SERVICE_MUL_URL",
                "http://calc-mul:8002/compute",
            ),
            calc_service_div_url=os.environ.get(
                "CALC_SERVICE_DIV_URL",
                "http://calc-div:8002/compute",
            ),
            calc_client_max_attempts=calc_client_max_attempts,
        )
