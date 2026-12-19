#!/usr/bin/env python3
# Linting: ruff check services/frontend/config.py
# Testing: pytest tests/unit/test_frontend_runtime.py tests/unit/test_frontend_discovery.py tests/unit/test_frontend_otel_tls.py
# Frameworks: ruff, pytest
"""Konfiguration des Frontend-Service aus Umgebungsvariablen.

Alle Verbindungsziele sind Container-DNS-Namen; Secrets werden ausschließlich
zur Laufzeit aus der Umgebung gelesen und nie als Default im Code hinterlegt.
"""

import os
from dataclasses import dataclass
from urllib.parse import quote_plus

from services.frontend.auth.seed import SeedAccount

_DEFAULT_SOAP_URL = "http://backend:8001/ws/calculator"
_DEFAULT_OTLP_ENDPOINT = "http://otel-collector:4317"
_DEFAULT_TRACES_URL = "https://otel-collector:4318/v1/traces"
_DEFAULT_OTLP_METRICS_URL = "https://otel-collector:4318/v1/metrics"
_DEFAULT_OTLP_LOGS_URL = "https://otel-collector:4318/v1/logs"
_DEFAULT_HEALTH_URL = "http://otel-collector:13133/"
_DEFAULT_METRICS_URL = "http://otel-collector:8888/metrics"


def _env(name: str, default: str) -> str:
    """Liest eine Umgebungsvariable und fällt bei leerem Wert auf ``default`` zurück."""
    value = os.environ.get(name)
    return value if value else default


def _env_int(name: str, default: int) -> int:
    """Liest eine Ganzzahl aus der Umgebung und ignoriert ungültige Werte."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    """Liest eine Fließkommazahl aus der Umgebung und ignoriert ungültige Werte."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    """Liest einen booleschen Schalter; ``1``/``true``/``yes`` gelten als wahr."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class FrontendSettings:
    """Laufzeiteinstellungen des Frontend-Service.

    Die statischen Defaults sind für Unit-Tests gedacht. Im Container wird die
    Instanz über :meth:`from_env` erzeugt, damit Passwörter und Ziel-Hosts aus
    der Umgebung stammen.
    """

    backend_soap_url: str = _DEFAULT_SOAP_URL
    soap_connect_timeout: float = 1.0
    soap_read_timeout: float = 2.0

    redis_dsn: str | None = None
    redis_host: str = "mq"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str | None = None
    redis_max_connections: int = 32

    database_dsn_override: str | None = None
    db_host: str = "db"
    db_port: int = 5432
    db_user: str = "calculator"
    db_password: str = ""
    db_name: str = "calculator"
    database_pool_min_size: int = 1
    database_pool_max_size: int = 10

    mq_timeout_ms: int = 5000

    otel_traces_url: str = _DEFAULT_TRACES_URL
    otel_metrics_export_url: str = _DEFAULT_OTLP_METRICS_URL
    otel_logs_export_url: str = _DEFAULT_OTLP_LOGS_URL
    otel_health_url: str = _DEFAULT_HEALTH_URL
    otel_metrics_url: str = _DEFAULT_METRICS_URL
    otlp_ca_cert_file: str | None = None
    otel_request_timeout: float = 5.0
    max_otel_payload_bytes: int = 262_144

    otlp_grpc_endpoint: str = _DEFAULT_OTLP_ENDPOINT
    enable_trace_export: bool = True
    enable_instrumentation: bool = True
    service_name: str = "calculator-frontend"

    trusted_proxy_host: str = "webui"

    enable_grpc_relay: bool = True
    relay_listen_host: str = "0.0.0.0"
    relay_listen_port: int = 4317
    collector_grpc_host: str = "otel-collector"
    collector_grpc_port: int = 4320

    seed_admin_password: str | None = None
    seed_user1_password: str | None = None
    seed_user2_password: str | None = None

    otlp_client_id: str | None = None
    otlp_client_secret: str | None = None
    otlp_client_secret_previous: str | None = None

    @classmethod
    def from_env(cls) -> "FrontendSettings":
        """Erzeugt Einstellungen aus den Container-Umgebungsvariablen."""
        return cls(
            backend_soap_url=_env("BACKEND_SOAP_URL", _DEFAULT_SOAP_URL),
            soap_connect_timeout=_env_float("SOAP_CONNECT_TIMEOUT", 1.0),
            soap_read_timeout=_env_float("SOAP_READ_TIMEOUT", 2.0),
            redis_dsn=os.environ.get("REDIS_URL") or None,
            redis_host=_env("REDIS_HOST", "mq"),
            redis_port=_env_int("REDIS_PORT", 6379),
            redis_db=_env_int("REDIS_DB", 0),
            redis_password=os.environ.get("REDIS_PASSWORD") or None,
            redis_max_connections=_env_int("REDIS_MAX_CONNECTIONS", 32),
            database_dsn_override=os.environ.get("POSTGRES_DSN") or None,
            db_host=_env("POSTGRES_HOST", "db"),
            db_port=_env_int("POSTGRES_PORT", 5432),
            db_user=_env("POSTGRES_USER", "calculator"),
            db_password=_env("POSTGRES_PASSWORD", ""),
            db_name=_env("POSTGRES_DB", "calculator"),
            database_pool_min_size=_env_int("DATABASE_POOL_MIN_SIZE", 1),
            database_pool_max_size=_env_int("DATABASE_POOL_MAX_SIZE", 10),
            mq_timeout_ms=_env_int("MQ_TIMEOUT_MS", 5000),
            otel_traces_url=_env("OTEL_TRACES_URL", _DEFAULT_TRACES_URL),
            otel_metrics_export_url=_env(
                "OTEL_METRICS_EXPORT_URL",
                _DEFAULT_OTLP_METRICS_URL,
            ),
            otel_logs_export_url=_env(
                "OTEL_LOGS_EXPORT_URL",
                _DEFAULT_OTLP_LOGS_URL,
            ),
            otel_health_url=_env("OTEL_HEALTH_URL", _DEFAULT_HEALTH_URL),
            otel_metrics_url=_env("OTEL_METRICS_URL", _DEFAULT_METRICS_URL),
            otlp_ca_cert_file=os.environ.get("OTLP_CA_CERT_FILE") or None,
            otel_request_timeout=_env_float("OTEL_REQUEST_TIMEOUT", 5.0),
            max_otel_payload_bytes=_env_int("OTEL_MAX_PAYLOAD_BYTES", 262_144),
            otlp_grpc_endpoint=_env("OTEL_EXPORTER_OTLP_ENDPOINT", _DEFAULT_OTLP_ENDPOINT),
            enable_trace_export=_env_bool("OTEL_TRACE_EXPORT", True),
            enable_instrumentation=_env_bool("OTEL_INSTRUMENTATION", True),
            service_name=_env("OTEL_SERVICE_NAME", "calculator-frontend"),
            trusted_proxy_host=_env("TRUSTED_PROXY_HOST", "webui"),
            enable_grpc_relay=_env_bool("OTEL_GRPC_RELAY", True),
            relay_listen_host=_env("OTEL_RELAY_LISTEN_HOST", "0.0.0.0"),
            relay_listen_port=_env_int("OTEL_RELAY_LISTEN_PORT", 4317),
            collector_grpc_host=_env("OTEL_COLLECTOR_HOST", "otel-collector"),
            collector_grpc_port=_env_int("OTEL_COLLECTOR_GRPC_PORT", 4320),
            seed_admin_password=os.environ.get("SEED_ADMIN_PASSWORD") or None,
            seed_user1_password=os.environ.get("SEED_USER1_PASSWORD") or None,
            seed_user2_password=os.environ.get("SEED_USER2_PASSWORD") or None,
            otlp_client_id=os.environ.get("OTLP_CLIENT_ID") or None,
            otlp_client_secret=os.environ.get("OTLP_CLIENT_SECRET") or None,
            otlp_client_secret_previous=os.environ.get("OTLP_CLIENT_SECRET_PREVIOUS") or None,
        )

    def redis_url(self) -> str:
        """Liefert die Redis-URL, vorzugsweise aus ``REDIS_URL``."""
        if self.redis_dsn:
            return self.redis_dsn
        credentials = ""
        if self.redis_password:
            credentials = f":{quote_plus(self.redis_password)}@"
        return f"redis://{credentials}{self.redis_host}:{self.redis_port}/{self.redis_db}"

    def seed_accounts(self) -> list[SeedAccount]:
        """Liefert die konfigurierten Startkonten in fester Reihenfolge.

        Die Reihenfolge ist ``admin``, ``user1``, ``user2``; nicht konfigurierte
        Konten fehlen. Leere Passwörter gelten als nicht konfiguriert.
        """
        accounts: list[SeedAccount] = []
        if self.seed_admin_password:
            accounts.append(
                SeedAccount(
                    username="admin",
                    password=self.seed_admin_password,
                    role="admin",
                )
            )
        if self.seed_user1_password:
            accounts.append(
                SeedAccount(
                    username="user1",
                    password=self.seed_user1_password,
                    role="user",
                )
            )
        if self.seed_user2_password:
            accounts.append(
                SeedAccount(
                    username="user2",
                    password=self.seed_user2_password,
                    role="user",
                )
            )
        return accounts

    def database_dsn(self) -> str:
        """Liefert den PostgreSQL-DSN, vorzugsweise aus ``POSTGRES_DSN``."""
        if self.database_dsn_override:
            return self.database_dsn_override
        user = quote_plus(self.db_user)
        if self.db_password:
            user = f"{user}:{quote_plus(self.db_password)}"
        database = quote_plus(self.db_name)
        return f"postgresql://{user}@{self.db_host}:{self.db_port}/{database}"
