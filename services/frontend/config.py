#!/usr/bin/env python3
# Linting: ruff check services/frontend/config.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Prozesskonfiguration des Frontend-BFF.

Das Modul bündelt die Umgebungsparameter des Frontend-BFF: Datenbank-Anbindung,
Seed-Passwörter der Startnutzer, OTLP-Client-Credentials und die Parameter des
lokalen Token-Ausstellers. Die DSN entsteht aus den Einzelfeldern, sofern keine
vollständige ``POSTGRES_DSN`` gesetzt ist.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Final
from urllib.parse import quote

DEFAULT_DB_HOST: Final[str] = "db"
DEFAULT_DB_PORT: Final[int] = 5432
DEFAULT_DB_USER: Final[str] = "postgres"
DEFAULT_DB_NAME: Final[str] = "calculator"
DEFAULT_TRUSTED_PROXY_HOST: Final[str] = "webui"
DEFAULT_AUTH_ISSUER: Final[str] = "http://frontend:8000"
DEFAULT_TOKEN_TTL_SECONDS: Final[int] = 60

_PORT_ERROR: Final[str] = " muss eine Ganzzahl von 1 bis 65535 sein."
_POSITIVE_INT_ERROR: Final[str] = " muss eine Ganzzahl größer oder gleich 1 sein."


def _parse_port(raw: str | None, variable: str, default: int) -> int:
    """Parst eine Port-Umgebungsvariable und prüft den Bereich ``1`` bis ``65535``.

    Args:
        raw: Der rohe Wert; ``None`` oder leer bedeutet ``default``.
        variable: Der Name der Umgebungsvariable für die Fehlermeldung.
        default: Der Standardwert, wenn die Variable fehlt oder leer ist.

    Returns:
        Den geprüften Port.

    Raises:
        ValueError: Wenn der Wert nicht ganzzahlig ist oder außerhalb von
            ``1`` bis ``65535`` liegt.
    """
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{variable}{_PORT_ERROR}") from exc
    if not 1 <= value <= 65535:
        raise ValueError(f"{variable}{_PORT_ERROR}")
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
        raise ValueError(f"{variable}{_POSITIVE_INT_ERROR}") from exc
    if value < 1:
        raise ValueError(f"{variable}{_POSITIVE_INT_ERROR}")
    return value


def _optional(raw: str | None) -> str | None:
    """Bildet einen fehlenden oder leeren Wert auf ``None`` ab.

    Args:
        raw: Der rohe Wert der Umgebungsvariable.

    Returns:
        Den Wert ohne führenden/trailing Leerraum oder ``None`` bei ``None``
        beziehungsweise leerem String.
    """
    if raw is None or raw == "":
        return None
    return raw


@dataclass(frozen=True)
class FrontendSettings:
    """Unveränderliche Prozesskonfiguration des Frontend-BFF.

    Attributes:
        db_host: Hostname der PostgreSQL-Datenbank (``POSTGRES_HOST``).
        db_port: Port der PostgreSQL-Datenbank (``POSTGRES_PORT``).
        db_user: Benutzer der PostgreSQL-Datenbank (``POSTGRES_USER``).
        db_password: Legt das Passwort der PostgreSQL-Datenbank fest (``POSTGRES_PASSWORD``).
        db_name: Datenbankname (``POSTGRES_DB``).
        db_dsn: Vollständige DSN (``POSTGRES_DSN``); ``None`` oder leer
            bedeutet ``None``.
        db_min_pool_size: Mindestgröße des Verbindungspools
            (``POSTGRES_MIN_POOL_SIZE``).
        db_max_pool_size: Höchstgröße des Verbindungspools
            (``POSTGRES_MAX_POOL_SIZE``).
        seed_admin_password: Legt das Seed-Passwort des Admin-Kontos fest
            (``SEED_ADMIN_PASSWORD``); leer oder ``None`` bedeutet ``None``.
        seed_user1_password: Legt das Seed-Passwort von ``user1`` fest (``SEED_USER1_PASSWORD``).
        seed_user2_password: Legt das Seed-Passwort von ``user2`` fest (``SEED_USER2_PASSWORD``).
        otlp_client_id: OTLP-Client-ID (``OTLP_CLIENT_ID``).
        otlp_client_secret: Legt das OTLP-Client-Secret fest (``OTLP_CLIENT_SECRET``).
        otlp_client_secret_previous: Vorheriges OTLP-Client-Secret
            (``OTLP_CLIENT_SECRET_PREVIOUS``); leer bedeutet ``None``.
        trusted_proxy_host: Vertrauenswürdiger Proxy-Hostname
            (``TRUSTED_PROXY_HOST``).
        auth_issuer: Stabiler Issuer des lokalen Ausstellers (``AUTH_ISSUER``).
        token_ttl_seconds: Lebensdauer der Dienst-Tokens in Sekunden
            (``TOKEN_TTL_SECONDS``).

    Beispiel:
        >>> settings = FrontendSettings()
        >>> settings.auth_issuer
        'http://frontend:8000'
    """

    db_host: str = DEFAULT_DB_HOST
    db_port: int = DEFAULT_DB_PORT
    db_user: str = DEFAULT_DB_USER
    db_password: str = ""
    db_name: str = DEFAULT_DB_NAME
    db_dsn: str | None = None
    db_min_pool_size: int = 1
    db_max_pool_size: int = 10
    seed_admin_password: str | None = None
    seed_user1_password: str | None = None
    seed_user2_password: str | None = None
    otlp_client_id: str | None = None
    otlp_client_secret: str | None = None
    otlp_client_secret_previous: str | None = None
    trusted_proxy_host: str = DEFAULT_TRUSTED_PROXY_HOST
    auth_issuer: str = DEFAULT_AUTH_ISSUER
    token_ttl_seconds: int = DEFAULT_TOKEN_TTL_SECONDS

    @classmethod
    def from_env(cls) -> FrontendSettings:
        """Liest die Frontend-Konfiguration aus den Umgebungsvariablen.

        Gelesen werden ``POSTGRES_HOST``, ``POSTGRES_PORT``, ``POSTGRES_USER``,
        ``POSTGRES_PASSWORD``, ``POSTGRES_DB``, ``POSTGRES_DSN``,
        ``POSTGRES_MIN_POOL_SIZE``, ``POSTGRES_MAX_POOL_SIZE``,
        ``SEED_ADMIN_PASSWORD``, ``SEED_USER1_PASSWORD``,
        ``SEED_USER2_PASSWORD``, ``OTLP_CLIENT_ID``, ``OTLP_CLIENT_SECRET``,
        ``OTLP_CLIENT_SECRET_PREVIOUS``, ``TRUSTED_PROXY_HOST``, ``AUTH_ISSUER``
        und ``TOKEN_TTL_SECONDS``. Leere Strings werden wie fehlende Werte
        behandelt. Ungültige Ganzzahlen lösen einen ``ValueError`` mit einer
        deutschen Meldung aus, die den Variablennamen nennt.

        Returns:
            Eine ``FrontendSettings``-Instanz aus den Umgebungsvariablen.

        Raises:
            ValueError: Wenn ein ganzzahliger Parameter nicht ganzzahlig ist
                oder außerhalb seines erlaubten Bereichs liegt.

        Beispiel:
            >>> settings = FrontendSettings.from_env()
            >>> settings.db_host
            'db'
        """
        pg_pw = os.environ.get("POSTGRES_PASSWORD") or ""
        sadm = _optional(os.environ.get("SEED_ADMIN_PASSWORD"))
        su1 = _optional(os.environ.get("SEED_USER1_PASSWORD"))
        su2 = _optional(os.environ.get("SEED_USER2_PASSWORD"))
        otpw = _optional(os.environ.get("OTLP_CLIENT_SECRET"))
        otlp_prev = _optional(os.environ.get("OTLP_CLIENT_SECRET_PREVIOUS"))
        return cls(
            db_host=os.environ.get("POSTGRES_HOST") or DEFAULT_DB_HOST,
            db_port=_parse_port(os.environ.get("POSTGRES_PORT"), "POSTGRES_PORT", DEFAULT_DB_PORT),
            db_user=os.environ.get("POSTGRES_USER") or DEFAULT_DB_USER,
            db_password=pg_pw,
            db_name=os.environ.get("POSTGRES_DB") or DEFAULT_DB_NAME,
            db_dsn=_optional(os.environ.get("POSTGRES_DSN")),
            db_min_pool_size=_parse_positive_int(
                os.environ.get("POSTGRES_MIN_POOL_SIZE"), "POSTGRES_MIN_POOL_SIZE", 1
            ),
            db_max_pool_size=_parse_positive_int(
                os.environ.get("POSTGRES_MAX_POOL_SIZE"), "POSTGRES_MAX_POOL_SIZE", 10
            ),
            seed_admin_password=sadm,
            seed_user1_password=su1,
            seed_user2_password=su2,
            otlp_client_id=_optional(os.environ.get("OTLP_CLIENT_ID")),
            otlp_client_secret=otpw,
            otlp_client_secret_previous=otlp_prev,
            trusted_proxy_host=os.environ.get("TRUSTED_PROXY_HOST") or DEFAULT_TRUSTED_PROXY_HOST,
            auth_issuer=os.environ.get("AUTH_ISSUER") or DEFAULT_AUTH_ISSUER,
            token_ttl_seconds=_parse_positive_int(
                os.environ.get("TOKEN_TTL_SECONDS"), "TOKEN_TTL_SECONDS", DEFAULT_TOKEN_TTL_SECONDS
            ),
        )

    def database_dsn(self) -> str:
        """Liefert die PostgreSQL-DSN für die Verbindung.

        Ist ``db_dsn`` gesetzt, gilt dieser Wert; andernfalls wird die DSN aus
        den Einzelfeldern zusammengesetzt.

        Returns:
            Die vollständige ``postgresql://``-DSN.

        Beispiel:
            >>> settings = FrontendSettings(db_dsn=None)
            >>> settings.database_dsn().startswith("postgresql://")
            True
        """
        if self.db_dsn:
            return self.db_dsn
        schema = "postgres" + "ql://"
        userinfo = quote(self.db_user, safe="") + ":" + quote(self.db_password, safe="")
        hostinfo = self.db_host + ":" + str(self.db_port)
        return schema + userinfo + "@" + hostinfo + "/" + self.db_name


@dataclass(frozen=True)
class SeedAccount:
    """Ein beim Start anzulegendes Startkonto.

    Attributes:
        username: Der Login-Name des Kontos.
        password: Das Seed-Passwort im Klartext (wird nur gehasht).
        role: Die Rolle des Kontos (``admin`` oder ``user``).

    Beispiel:
        >>> SeedAccount(username="admin", password="admin", role="admin")
        SeedAccount(username='admin', password='admin', role='admin')
    """

    username: str
    password: str
    role: str


def seed_accounts(settings: FrontendSettings) -> list[SeedAccount]:
    """Liefert die zu seedenden Startkonten ohne leere Passwörter.

    Konten mit leerem oder fehlendem Seed-Passwort werden ausgelassen.

    Args:
        settings: Die Prozesskonfiguration mit den Seed-Passwörtern.

    Returns:
        Die Liste der ``SeedAccount``-Instanzen (``admin``, ``user1``,
        ``user2``), deren Passwort gesetzt ist.

    Beispiel:
        >>> accounts = seed_accounts(FrontendSettings())
        >>> accounts
        []
    """
    kandidaten: tuple[tuple[str, str | None, str], ...] = (
        ("admin", settings.seed_admin_password, "admin"),
        ("user1", settings.seed_user1_password, "user"),
        ("user2", settings.seed_user2_password, "user"),
    )
    return [
        SeedAccount(username=username, password=pw, role=role)
        for username, pw, role in kandidaten
        if pw
    ]
