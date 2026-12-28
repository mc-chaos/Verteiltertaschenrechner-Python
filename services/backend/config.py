#!/usr/bin/env python3
# Linting: ruff check services/backend/config.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Prozesskonfiguration des Backend-Dispatchs.

Das Backend berechnet Ergebnisse nicht mehr selbst, sondern leitet sie an die
calcops-Microservices weiter. Dieses Modul bündelt die Endpunkt-URLs der vier
Services und die Retry-Konfiguration des HTTP-Clients.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final

from services.backend.auth import DEFAULT_AUTH_ISSUER, DEFAULT_AUTH_JWKS_URL
from services.shared.decimal_math import Operator

DEFAULT_ENDPOINTS: Final[dict[Operator, str]] = {
    "+": "http://calc-add:8002/compute",
    "-": "http://calc-sub:8002/compute",
    "*": "http://calc-mul:8002/compute",
    "/": "http://calc-div:8002/compute",
}

DEFAULT_MAX_ATTEMPTS: Final[int] = 3

_ENDPOINT_VARIABLES: Final[dict[Operator, str]] = {
    "+": "CALC_SERVICE_ADD_URL",
    "-": "CALC_SERVICE_SUB_URL",
    "*": "CALC_SERVICE_MUL_URL",
    "/": "CALC_SERVICE_DIV_URL",
}

_ATTEMPTS_ERROR: Final = "CALC_CLIENT_MAX_ATTEMPTS muss eine Ganzzahl von 1 bis 3 sein."


def _parse_port(raw: str | None, variable: str, default: int) -> int:
    """Parst eine Port-Umgebungsvariable und prüft den Bereich ``1`` bis ``65535``.

    Args:
        raw: Der rohe Wert; ``None`` oder leer bedeutet ``default``.
        variable: Der Name der Umgebungsvariable für die Fehlermeldung.
        default: Der Standardwert, wenn die Variable fehlt oder leer ist.

    Returns:
        Der geprüfte Port.

    Raises:
        ValueError: Wenn der Wert nicht ganzzahlig ist oder außerhalb von
            ``1`` bis ``65535`` liegt.
    """
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{variable} muss eine Ganzzahl von 1 bis 65535 sein.") from exc
    if not 1 <= value <= 65535:
        raise ValueError(f"{variable} muss eine Ganzzahl von 1 bis 65535 sein.")
    return value


def _parse_positive_int(raw: str | None, variable: str, default: int) -> int:
    """Parst eine Ganzzahl-Umgebungsvariable und prüft ``größer oder gleich 1``.

    Args:
        raw: Der rohe Wert; ``None`` oder leer bedeutet ``default``.
        variable: Der Name der Umgebungsvariable für die Fehlermeldung.
        default: Der Standardwert, wenn die Variable fehlt oder leer ist.

    Returns:
        Die geprüfte positive Ganzzahl.

    Raises:
        ValueError: Wenn der Wert nicht ganzzahlig ist oder kleiner als ``1``.
    """
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{variable} muss eine Ganzzahl größer oder gleich 1 sein.") from exc
    if value < 1:
        raise ValueError(f"{variable} muss eine Ganzzahl größer oder gleich 1 sein.")
    return value


def _parse_max_attempts(raw: str | None) -> int:
    """Parst ``CALC_CLIENT_MAX_ATTEMPTS`` und prüft den Wertebereich.

    Args:
        raw: Der rohe Wert der Umgebungsvariable; ``None`` bedeutet Default.

    Returns:
        Die geprüfte Höchstzahl der Versuche.

    Raises:
        ValueError: Wenn der Wert nicht ganzzahlig, leer oder außerhalb von
            ``1`` bis ``3`` liegt.
    """
    if raw is None:
        return DEFAULT_MAX_ATTEMPTS
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(_ATTEMPTS_ERROR) from exc
    if not 1 <= value <= 3:
        raise ValueError(_ATTEMPTS_ERROR)
    return value


@dataclass(frozen=True)
class CalcDispatchSettings:
    """Unveränderliche Dispatch-Konfiguration des Backends.

    Attributes:
        endpoints: Mapping von Operator auf die Endpunkt-URL des zugehörigen
            calcops-Service.
        max_attempts: Höchstzahl der Versuche pro Berechnung (``1`` bis ``3``).

    Beispiel:
        >>> CalcDispatchSettings(
        ...     endpoints={"+": "http://calc-add:8002/compute"},
        ...     max_attempts=3,
        ... )
        CalcDispatchSettings(endpoints={'+': 'http://calc-add:8002/compute'}, max_attempts=3)
    """

    endpoints: Mapping[Operator, str]
    max_attempts: int

    @classmethod
    def from_env(cls) -> CalcDispatchSettings:
        """Liest die Dispatch-Konfiguration aus den Umgebungsvariablen.

        Gelesen werden ``CALC_SERVICE_ADD_URL``, ``CALC_SERVICE_SUB_URL``,
        ``CALC_SERVICE_MUL_URL`` und ``CALC_SERVICE_DIV_URL``. Fehlt eine
        Variable, gilt der jeweilige Standardwert aus ``DEFAULT_ENDPOINTS``.
        Zusätzlich wird ``CALC_CLIENT_MAX_ATTEMPTS`` gelesen: erlaubt ist eine
        Ganzzahl von ``1`` bis ``3``, fehlt die Variable, gilt ``3``. Ein
        nicht ganzzahliger, leerer oder außerhalb des Bereichs liegender Wert
        löst einen ``ValueError`` mit der Meldung
        ``CALC_CLIENT_MAX_ATTEMPTS muss eine Ganzzahl von 1 bis 3 sein.`` aus.

        Returns:
            Eine ``CalcDispatchSettings``-Instanz aus den Umgebungsvariablen.

        Raises:
            ValueError: Wenn ``CALC_CLIENT_MAX_ATTEMPTS`` nicht ganzzahlig,
                leer oder außerhalb des Bereichs ``1`` bis ``3`` liegt.

        Beispiel:
            >>> settings = CalcDispatchSettings.from_env()
            >>> settings.max_attempts
            3
        """
        endpoints: dict[Operator, str] = {
            operator: os.environ.get(variable) or DEFAULT_ENDPOINTS[operator]
            for operator, variable in _ENDPOINT_VARIABLES.items()
        }
        max_attempts = _parse_max_attempts(os.environ.get("CALC_CLIENT_MAX_ATTEMPTS"))
        return cls(endpoints=endpoints, max_attempts=max_attempts)


@dataclass(frozen=True)
class BackendSettings:
    """Unveränderliche Prozesskonfiguration des Backends.

    Bündelt alle Betriebsparameter des Backend-Dispatchs: OpenTelemetry,
    gRPC-Port, Worker-Limits sowie die Verbindungsdaten für PostgreSQL und
    Redis. Die Dispatch-Konfiguration (calcops-Endpunkte und Retry) steckt in
    ``CalcDispatchSettings``.

    Attributes:
        service_name: OpenTelemetry-Dienstname aus ``OTEL_SERVICE_NAME``.
        otlp_endpoint: OTLP-Endpunkt aus ``OTEL_EXPORTER_OTLP_ENDPOINT``;
            ``None`` oder leer bedeutet ``None``.
        grpc_port: Port des gRPC-Servers (``BACKEND_GRPC_PORT``, ``1`` bis
            ``65535``).
        worker_max_concurrency: Gleichzeitige Berechnungen
            (``WORKER_MAX_CONCURRENCY``, größer oder gleich ``1``).
        worker_max_pending: Maximale Anzahl wartender Aufträge
            (``WORKER_MAX_PENDING``, größer oder gleich ``1``).
        postgres_host: Hostname der PostgreSQL-Datenbank (``POSTGRES_HOST``).
        postgres_port: Port der PostgreSQL-Datenbank (``POSTGRES_PORT``).
        postgres_user: Benutzer der PostgreSQL-Datenbank (``POSTGRES_USER``).
        postgres_password: Legt das Passwort der PostgreSQL-Datenbank fest
            (``POSTGRES_PASSWORD``).
        postgres_database: Datenbankname (``POSTGRES_DB``).
        postgres_min_pool_size: Mindestgröße des Verbindungspools
            (``POSTGRES_MIN_POOL_SIZE``).
        postgres_max_pool_size: Höchstgröße des Verbindungspools
            (``POSTGRES_MAX_POOL_SIZE``).
        redis_host: Hostname des Redis-Servers (``REDIS_HOST``).
        redis_port: Port des Redis-Servers (``REDIS_PORT``).
        redis_password: Legt das Passwort des Redis-Servers fest (``REDIS_PASSWORD``).
        auth_jwks_url: JWKS-URL des lokalen Token-Ausstellers
            (``AUTH_JWKS_URL``).
        auth_issuer: Erwarteter JWT-Issuer des Tokens (``AUTH_ISSUER``).
        calc_dispatch: Dispatch-Konfiguration für die calcops-Services.

    Beispiel:
        >>> settings = BackendSettings(grpc_port=50051)
        >>> settings.service_name
        'calculator-backend'
    """

    service_name: str = "calculator-backend"
    otlp_endpoint: str | None = None
    grpc_port: int = 50051
    worker_max_concurrency: int = 16
    worker_max_pending: int = 128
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
    auth_jwks_url: str = DEFAULT_AUTH_JWKS_URL
    auth_issuer: str = DEFAULT_AUTH_ISSUER
    calc_dispatch: CalcDispatchSettings = field(
        default_factory=lambda: CalcDispatchSettings(
            endpoints=dict(DEFAULT_ENDPOINTS), max_attempts=DEFAULT_MAX_ATTEMPTS
        )
    )

    @classmethod
    def from_env(cls) -> BackendSettings:
        """Liest die Backend-Konfiguration aus den Umgebungsvariablen.

        Gelesen werden ``OTEL_SERVICE_NAME`` (Standard ``calculator-backend``),
        ``OTEL_EXPORTER_OTLP_ENDPOINT`` (leer oder fehlend ergibt ``None``),
        ``BACKEND_GRPC_PORT`` (Standard ``50051``),
        ``WORKER_MAX_CONCURRENCY`` (Standard ``16``),
        ``WORKER_MAX_PENDING`` (Standard ``128``), ``POSTGRES_HOST``,
        ``POSTGRES_PORT``, ``POSTGRES_USER``, ``POSTGRES_PASSWORD``,
        ``POSTGRES_DB``, ``POSTGRES_MIN_POOL_SIZE``,
        ``POSTGRES_MAX_POOL_SIZE``, ``REDIS_HOST``, ``REDIS_PORT``,
        ``REDIS_PASSWORD``, ``AUTH_JWKS_URL`` (Standard
        ``http://frontend:8000/auth/jwks``) und ``AUTH_ISSUER`` (Standard
        ``http://frontend:8000``). Leere Strings werden wie fehlende Werte
        behandelt.
        Die Dispatch-Konfiguration wird über ``CalcDispatchSettings.from_env()``
        gelesen. Ungültige Ganzzahlen oder Werte außerhalb des Bereichs lösen
        einen ``ValueError`` mit einer deutschen Meldung aus, die den
        Variablennamen nennt (zum Beispiel ``BACKEND_GRPC_PORT muss eine
        Ganzzahl von 1 bis 65535 sein.`` oder ``WORKER_MAX_CONCURRENCY muss
        eine Ganzzahl größer oder gleich 1 sein.``).

        Returns:
            Eine ``BackendSettings``-Instanz aus den Umgebungsvariablen.

        Raises:
            ValueError: Wenn ein ganzzahliger Parameter nicht ganzzahlig ist
                oder außerhalb seines erlaubten Bereichs liegt.
        """
        service_name = os.environ.get("OTEL_SERVICE_NAME") or "calculator-backend"
        otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or None
        grpc_port = _parse_port(os.environ.get("BACKEND_GRPC_PORT"), "BACKEND_GRPC_PORT", 50051)
        worker_max_concurrency = _parse_positive_int(
            os.environ.get("WORKER_MAX_CONCURRENCY"), "WORKER_MAX_CONCURRENCY", 16
        )
        worker_max_pending = _parse_positive_int(
            os.environ.get("WORKER_MAX_PENDING"), "WORKER_MAX_PENDING", 128
        )
        postgres_host = os.environ.get("POSTGRES_HOST") or "db"
        postgres_port = _parse_port(os.environ.get("POSTGRES_PORT"), "POSTGRES_PORT", 5432)
        postgres_user = os.environ.get("POSTGRES_USER") or "postgres"
        pg_pw = os.environ.get("POSTGRES_PASSWORD") or ""
        postgres_database = os.environ.get("POSTGRES_DB") or "calculator"
        postgres_min_pool_size = _parse_positive_int(
            os.environ.get("POSTGRES_MIN_POOL_SIZE"), "POSTGRES_MIN_POOL_SIZE", 1
        )
        postgres_max_pool_size = _parse_positive_int(
            os.environ.get("POSTGRES_MAX_POOL_SIZE"), "POSTGRES_MAX_POOL_SIZE", 10
        )
        redis_host = os.environ.get("REDIS_HOST") or "mq"
        redis_port = _parse_port(os.environ.get("REDIS_PORT"), "REDIS_PORT", 6379)
        mq_pw = os.environ.get("REDIS_PASSWORD") or ""
        auth_jwks_url = os.environ.get("AUTH_JWKS_URL") or DEFAULT_AUTH_JWKS_URL
        auth_issuer = os.environ.get("AUTH_ISSUER") or DEFAULT_AUTH_ISSUER
        calc_dispatch = CalcDispatchSettings.from_env()
        return cls(
            service_name=service_name,
            otlp_endpoint=otlp_endpoint,
            grpc_port=grpc_port,
            worker_max_concurrency=worker_max_concurrency,
            worker_max_pending=worker_max_pending,
            postgres_host=postgres_host,
            postgres_port=postgres_port,
            postgres_user=postgres_user,
            postgres_password=pg_pw,
            postgres_database=postgres_database,
            postgres_min_pool_size=postgres_min_pool_size,
            postgres_max_pool_size=postgres_max_pool_size,
            redis_host=redis_host,
            redis_port=redis_port,
            redis_password=mq_pw,
            auth_jwks_url=auth_jwks_url,
            auth_issuer=auth_issuer,
            calc_dispatch=calc_dispatch,
        )
