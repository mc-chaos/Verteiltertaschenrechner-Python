#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_config.py
# Testing: pytest tests/unit/test_frontend_config.py
# Frameworks: ruff, pytest

"""Unit-Tests für die Frontend-Konfiguration und das Rate-Limiting (TASK-60/61).

Geprüft werden FrontendSettings.from_env (Defaults, Overrides, leere Werte,
ungültige Ganzzahlen mit exakter deutscher Meldung), database_dsn,
seed_accounts, resolve_client_address sowie Login- und Mint-Rate-Limiter mit
injizierbarer Uhr; TASK-61 ergänzt die gRPC-, Redis- und OTel-Parameter. Die
Test-IPs stammen aus den Dokumentationsnetzen TEST-NET-1/TEST-NET-3 und sind
keine echten Adressen.
"""

from __future__ import annotations

import os
from contextlib import AbstractAsyncContextManager
from types import TracebackType
from typing import Final
from urllib.parse import unquote, urlsplit

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import pytest

from services.frontend.app import create_frontend_app
from services.frontend.client_address import resolve_client_address
from services.frontend.config import FrontendSettings, SeedAccount, seed_accounts
from services.frontend.rate_limit import LoginRateLimiter, MintRateLimiter, WindowRateLimiter

PORT_FEHLER: Final[str] = "POSTGRES_PORT muss eine Ganzzahl von 1 bis 65535 sein."
TRUSTED: Final[str] = "webui"
CLIENT_IP: Final[str] = "192.0.2.10"
PEER_IP: Final[str] = "203.0.113.5"


class FakeUhr:
    """Benannte monotone Zeitquelle mit einfrierbarer und stellbarer Zeit."""

    def __init__(self, start: float = 1000.0) -> None:
        """Initialisiert die Uhr mit einem festen Startwert."""
        self._jetzt = start

    def now(self) -> float:
        """Liefert den aktuellen eingefrorenen Zeitwert."""
        return self._jetzt

    def advance(self, sekunden: float) -> None:
        """Stellt die Uhr um die gegebenen Sekunden vor."""
        self._jetzt += sekunden


def test_from_env_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leere Umgebung: alle dokumentierten Standardwerte gelten."""
    monkeypatch.setattr(os, "environ", {})
    settings = FrontendSettings.from_env()
    assert settings.db_host == "db"
    assert settings.db_port == 5432
    assert settings.db_user == "postgres"
    assert settings.db_name == "calculator"
    assert settings.db_dsn is None
    assert settings.db_min_pool_size == 1
    assert settings.db_max_pool_size == 10
    assert settings.seed_admin_password is None
    assert settings.otlp_client_id is None
    assert settings.otlp_client_secret_previous is None
    assert settings.trusted_proxy_host == "webui"
    assert settings.auth_issuer == "http://frontend:8000"
    assert settings.token_ttl_seconds == 60


def test_from_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Gesetzte Variablen überschreiben die Defaults vollständig."""
    werte = {
        "POSTGRES_HOST": "db-intern",
        "POSTGRES_PORT": "5433",
        "POSTGRES_USER": "app",
        "POSTGRES_DB": "rechner",
        "POSTGRES_MIN_POOL_SIZE": "2",
        "POSTGRES_MAX_POOL_SIZE": "20",
        "SEED_ADMIN_PASSWORD": "adm-pw",
        "OTLP_CLIENT_ID": "sender-1",
        "TRUSTED_PROXY_HOST": "proxy",
        "AUTH_ISSUER": "http://issuer.test",
        "TOKEN_TTL_SECONDS": "90",
    }
    monkeypatch.setattr(os, "environ", werte)
    settings = FrontendSettings.from_env()
    assert settings.db_host == "db-intern"
    assert settings.db_port == 5433
    assert settings.db_user == "app"
    assert settings.db_name == "rechner"
    assert settings.db_min_pool_size == 2
    assert settings.db_max_pool_size == 20
    assert settings.seed_admin_password == "adm-pw"
    assert settings.otlp_client_id == "sender-1"
    assert settings.trusted_proxy_host == "proxy"
    assert settings.auth_issuer == "http://issuer.test"
    assert settings.token_ttl_seconds == 90


def test_from_env_leere_werte_wie_fehlend(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leere Strings gelten wie fehlende Werte (Defaults beziehungsweise None)."""
    leere = {
        name: ""
        for name in (
            "POSTGRES_HOST",
            "POSTGRES_PORT",
            "POSTGRES_DSN",
            "SEED_ADMIN_PASSWORD",
            "OTLP_CLIENT_SECRET_PREVIOUS",
            "TOKEN_TTL_SECONDS",
        )
    }
    monkeypatch.setattr(os, "environ", leere)
    settings = FrontendSettings.from_env()
    assert settings.db_host == "db"
    assert settings.db_port == 5432
    assert settings.db_dsn is None
    assert settings.seed_admin_password is None
    assert settings.otlp_client_secret_previous is None
    assert settings.token_ttl_seconds == 60


@pytest.mark.parametrize(
    "roh", ["abc", "0", "65536", "-1"], ids=["text", "null", "zu-gross", "negativ"]
)
def test_from_env_ungueltiger_port(monkeypatch: pytest.MonkeyPatch, roh: str) -> None:
    """Ungültige Ports lösen ValueError mit exakter deutscher Meldung aus."""
    monkeypatch.setattr(os, "environ", {"POSTGRES_PORT": roh})
    with pytest.raises(ValueError) as excinfo:
        FrontendSettings.from_env()
    assert str(excinfo.value) == PORT_FEHLER


@pytest.mark.parametrize(
    ("variable", "roh"),
    [
        ("POSTGRES_MIN_POOL_SIZE", "0"),
        ("POSTGRES_MAX_POOL_SIZE", "abc"),
        ("TOKEN_TTL_SECONDS", "-5"),
    ],
    ids=["min-null", "max-text", "ttl-negativ"],
)
def test_from_env_ungueltige_positive_ganzzahl(
    monkeypatch: pytest.MonkeyPatch, variable: str, roh: str
) -> None:
    """Nicht-positive Ganzzahlen lösen ValueError mit Variablennamen aus."""
    monkeypatch.setattr(os, "environ", {variable: roh})
    with pytest.raises(ValueError) as excinfo:
        FrontendSettings.from_env()
    assert str(excinfo.value) == f"{variable} muss eine Ganzzahl größer oder gleich 1 sein."


def test_database_dsn_aus_einzelfeldern() -> None:
    """Ohne db_dsn wird die DSN aus den Einzelfeldern zusammengesetzt."""
    settings = FrontendSettings(
        db_host="db", db_port=5432, db_user="app", db_password="pw", db_name="rechner"
    )
    assert settings.database_dsn() == "postgresql://" + "app:pw@" + "db:5432/rechner"


def test_database_dsn_bevorzugt_vollstaendige_dsn() -> None:
    """Eine gesetzte db_dsn hat Vorrang vor den Einzelfeldern."""
    voll = "postgresql://" + "anderer:pw@" + "db2:6000/andere"
    settings = FrontendSettings(db_dsn=voll)
    assert settings.database_dsn() == voll


def test_database_dsn_percent_encoded_userinfo() -> None:
    """F5: Sonderzeichen in User/Passwort werden percent-encoded in die DSN gesetzt."""
    settings = FrontendSettings(
        db_host="db",
        db_port=5432,
        db_user="app@x",
        db_password="p@ss" + ":w/rd",
        db_name="calculator",
    )
    dsn = settings.database_dsn()
    assert dsn == "postgresql://" + "app%40x:p%40ss%3Aw%2Frd@" + "db:5432/calculator"
    teile = urlsplit(dsn)
    assert unquote(teile.username or "") == "app@x"
    assert unquote(teile.password or "") == "p@ss" + ":w/rd"
    assert teile.hostname == "db"
    assert teile.port == 5432
    assert teile.path == "/calculator"


def test_seed_accounts_alle_drei_in_reihenfolge() -> None:
    """Alle drei Startkonten erscheinen in der Reihenfolge admin, user1, user2."""
    settings = FrontendSettings(
        seed_admin_password="adm-pw", seed_user1_password="u1-pw", seed_user2_password="u2-pw"
    )
    assert seed_accounts(settings) == [
        SeedAccount(username="admin", password="adm-pw", role="admin"),
        SeedAccount(username="user1", password="u1-pw", role="user"),
        SeedAccount(username="user2", password="u2-pw", role="user"),
    ]


@pytest.mark.parametrize("leer", [None, ""], ids=["none", "leer"])
def test_seed_accounts_ueberspringt_leere_passwoerter(leer: str | None) -> None:
    """Konten ohne Seed-Passwort werden ausgelassen."""
    settings = FrontendSettings(seed_admin_password=leer, seed_user1_password="u1-pw")
    konten = seed_accounts(settings)
    assert [konto.username for konto in konten] == ["user1"]


def test_seed_accounts_standard_leer() -> None:
    """Ohne gesetzte Seed-Passwörter gibt es keine Startkonten."""
    assert seed_accounts(FrontendSettings()) == []


def test_resolve_client_address_ohne_adressen_unknown() -> None:
    """Ohne Peer und ohne Header lautet die Adresse unknown."""
    assert resolve_client_address(None, None, trusted_proxy_host=TRUSTED) == "unknown"


def test_resolve_client_address_peer_ohne_header() -> None:
    """Ohne X-Forwarded-For bleibt die Peer-Adresse maßgeblich."""
    assert resolve_client_address(PEER_IP, None, trusted_proxy_host=TRUSTED) == PEER_IP


def test_resolve_client_address_trusted_proxy_eine_gueltige_ip() -> None:
    """Nur vom vertrauenswürdigen Proxy mit genau einer gültigen IP gilt XFF."""
    assert resolve_client_address(TRUSTED, CLIENT_IP, trusted_proxy_host=TRUSTED) == CLIENT_IP


@pytest.mark.parametrize(
    ("peer", "xff"),
    [
        (PEER_IP, CLIENT_IP),
        (TRUSTED, f"{CLIENT_IP}, {PEER_IP}"),
        (TRUSTED, "keine-ip"),
        (TRUSTED, ""),
        (TRUSTED, None),
    ],
    ids=["untrusted-peer", "zwei-ips", "ungueltige-ip", "leer", "fehlt"],
)
def test_resolve_client_address_faellt_auf_peer_zurueck(peer: str, xff: str | None) -> None:
    """Untrusted Peer, Mehrfach-IPs oder ungültige IPs: die Peer-Adresse gilt."""
    assert resolve_client_address(peer, xff, trusted_proxy_host=TRUSTED) == peer


def test_login_limiter_fuenf_versuche_je_fenster() -> None:
    """Login erlaubt fünf Versuche; der sechste liefert Retry-After 1 bis 60."""
    limiter = LoginRateLimiter()
    for _ in range(5):
        assert limiter.allow("admin") is None
    retry = limiter.allow("admin")
    assert retry is not None
    assert 1 <= retry <= 60


def test_mint_limiter_dreissig_versuche_je_fenster() -> None:
    """Minting erlaubt 30 Versuche; der 31. liefert Retry-After 1 bis 60."""
    limiter = MintRateLimiter()
    for _ in range(30):
        assert limiter.allow("sub-1") is None
    retry = limiter.allow("sub-1")
    assert retry is not None
    assert 1 <= retry <= 60


def test_limiter_reset_gibt_schluessel_frei() -> None:
    """reset setzt den Zähler zurück; danach sind wieder Versuche erlaubt."""
    limiter = LoginRateLimiter()
    for _ in range(5):
        limiter.allow("admin")
    assert limiter.allow("admin") is not None
    limiter.reset("admin")
    assert limiter.allow("admin") is None


def test_limiter_getrennte_schluessel() -> None:
    """Verschiedene Schlüssel haben getrennte Zähler."""
    limiter = LoginRateLimiter()
    for _ in range(5):
        limiter.allow("admin")
    assert limiter.allow("admin") is not None
    assert limiter.allow("user1") is None


def test_limiter_fenster_laeuft_ab() -> None:
    """Nach Ablauf des Fensters zählt der Limiter von vorn (injizierte Uhr)."""
    uhr = FakeUhr()
    limiter = WindowRateLimiter(max_attempts=2, window_seconds=60.0, clock=uhr.now)
    assert limiter.allow("k") is None
    assert limiter.allow("k") is None
    retry = limiter.allow("k")
    assert retry is not None
    assert 1 <= retry <= 60
    uhr.advance(61.0)
    assert limiter.allow("k") is None


def test_limiter_retry_after_schrumpft_mit_fenster() -> None:
    """Retry-After nennt die Restzeit des Fensters, nicht die volle Fensterlänge."""
    uhr = FakeUhr()
    limiter = WindowRateLimiter(max_attempts=1, window_seconds=60.0, clock=uhr.now)
    assert limiter.allow("k") is None
    uhr.advance(30.0)
    retry = limiter.allow("k")
    assert retry is not None
    assert 1 <= retry <= 30


class FakePoolTransaktion:
    """Benannter Transaktions-Kontext ohne Seiteneffekte."""

    async def __aenter__(self) -> None:
        """Beginnt die Schein-Transaktion."""
        return None

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Beendet die Schein-Transaktion; Ausnahmen werden nicht verschluckt."""
        return False


class FakePoolVerbindung:
    """Benannte Migrations-Verbindung: beantwortet Historien-Abfragen mit None."""

    async def fetchval(self, query: str, *args: object) -> object:
        """Keine gespeicherte Checksumme: jede Migration gilt als ausstehend."""
        return None

    async def execute(self, query: str, *args: object) -> object:
        """Führt Schein-SQL ohne Seiteneffekte aus."""
        return None

    def transaction(self) -> AbstractAsyncContextManager[None]:
        """Liefert den benannten Transaktions-Kontext."""
        return FakePoolTransaktion()


class FakePoolKontext:
    """Benannter Pool-Kontext: leiht die Schein-Verbindung."""

    async def __aenter__(self) -> FakePoolVerbindung:
        """Leiht die Schein-Verbindung aus."""
        return FakePoolVerbindung()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Gibt die Verbindung zurück; Ausnahmen werden nicht verschluckt."""
        return False


class FakeDbPool:
    """Benannter DB-Pool: leiht Schein-Verbindungen und protokolliert close."""

    def __init__(self) -> None:
        """Initialisiert den Pool."""
        self.geschlossen = False

    def acquire(self) -> AbstractAsyncContextManager[object]:
        """Entleiht eine Schein-Verbindung."""
        return FakePoolKontext()

    async def close(self) -> None:
        """Protokolliert das Schließen."""
        self.geschlossen = True


class FakeCreatePool:
    """Benannte Attrappe für ``asyncpg.create_pool``: zeichnet die Kwargs auf."""

    def __init__(self) -> None:
        """Initialisiert das Aufrufprotokoll und den Schein-Pool."""
        self.aufrufe: list[dict[str, object]] = []
        self.pool = FakeDbPool()

    async def __call__(self, **kwargs: object) -> FakeDbPool:
        """Protokolliert die Kwargs und liefert den Schein-Pool."""
        self.aufrufe.append(kwargs)
        return self.pool


async def test_pool_bau_nutzt_vollstaendige_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    """F2: bei gesetzter ``db_dsn`` reicht der Pool-Aufbau die DSN an create_pool."""
    dsn = "postgresql://" + "dsnuser:pw@dbhost:5432/dsnbase"
    settings = FrontendSettings(db_dsn=dsn)
    fake = FakeCreatePool()
    monkeypatch.setattr(asyncpg, "create_pool", fake)
    app = create_frontend_app(settings)
    async with app.router.lifespan_context(app):
        pass
    assert len(fake.aufrufe) == 1
    assert fake.aufrufe[0].get("dsn") == settings.database_dsn()
    assert fake.pool.geschlossen is True


def test_from_env_neue_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """TASK-61: Defaults für gRPC, Redis und OTel gelten in leerer Umgebung."""
    monkeypatch.setattr(os, "environ", {})
    settings = FrontendSettings.from_env()
    assert settings.backend_grpc_target == "backend:50051"
    assert settings.grpc_timeout_seconds == 2.0
    assert settings.mq_timeout_ms == 5000
    assert settings.redis_url is None
    assert settings.redis_host == "mq"
    assert settings.redis_port == 6379
    assert settings.redis_password == ""
    assert settings.redis_max_connections >= 32
    assert settings.otel_traces_url == "https://otel-collector:4318/v1/traces"
    assert settings.otel_metrics_url == "https://otel-collector:4318/v1/metrics"
    assert settings.otel_logs_url == "https://otel-collector:4318/v1/logs"
    assert settings.otlp_ca_cert_file is None
    assert settings.otel_request_timeout_seconds == 5.0
    assert settings.otel_max_payload_bytes == 262144


def test_from_env_neue_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """TASK-61: gesetzte Variablen überschreiben die gRPC-/Redis-/OTel-Defaults."""
    werte = {
        "BACKEND_GRPC_TARGET": "backend-intern:50052",
        "GRPC_TIMEOUT": "3.5",
        "MQ_TIMEOUT_MS": "250",
        "REDIS_URL": "redis://:" + "rd-pw@" + "mq:6379/0",
        "REDIS_HOST": "mq-intern",
        "REDIS_PORT": "6380",
        "REDIS_PASSWORD": "rd-pw",
        "REDIS_MAX_CONNECTIONS": "64",
        "OTEL_TRACES_URL": "https://collector.test:4318/v1/traces",
        "OTEL_METRICS_EXPORT_URL": "https://collector.test:4318/v1/metrics",
        "OTEL_LOGS_EXPORT_URL": "https://collector.test:4318/v1/logs",
        "OTLP_CA_CERT_FILE": "/certs/ca.crt",
        "OTEL_REQUEST_TIMEOUT": "7.5",
        "OTEL_MAX_PAYLOAD_BYTES": "1024",
    }
    monkeypatch.setattr(os, "environ", werte)
    settings = FrontendSettings.from_env()
    assert settings.backend_grpc_target == "backend-intern:50052"
    assert settings.grpc_timeout_seconds == 3.5
    assert settings.mq_timeout_ms == 250
    assert settings.redis_url == "redis://:" + "rd-pw@" + "mq:6379/0"
    assert settings.redis_host == "mq-intern"
    assert settings.redis_port == 6380
    assert settings.redis_password == "rd-pw"
    assert settings.redis_max_connections == 64
    assert settings.otel_traces_url == "https://collector.test:4318/v1/traces"
    assert settings.otel_metrics_url == "https://collector.test:4318/v1/metrics"
    assert settings.otel_logs_url == "https://collector.test:4318/v1/logs"
    assert settings.otlp_ca_cert_file == "/certs/ca.crt"
    assert settings.otel_request_timeout_seconds == 7.5
    assert settings.otel_max_payload_bytes == 1024


def test_from_env_neue_leere_werte_wie_fehlend(monkeypatch: pytest.MonkeyPatch) -> None:
    """TASK-61: leere Strings gelten wie fehlende Werte (Defaults beziehungsweise None)."""
    leere = {
        name: ""
        for name in (
            "BACKEND_GRPC_TARGET",
            "GRPC_TIMEOUT",
            "MQ_TIMEOUT_MS",
            "REDIS_URL",
            "REDIS_HOST",
            "REDIS_PORT",
            "REDIS_PASSWORD",
            "REDIS_MAX_CONNECTIONS",
            "OTEL_TRACES_URL",
            "OTEL_METRICS_EXPORT_URL",
            "OTEL_LOGS_EXPORT_URL",
            "OTLP_CA_CERT_FILE",
            "OTEL_REQUEST_TIMEOUT",
            "OTEL_MAX_PAYLOAD_BYTES",
        )
    }
    monkeypatch.setattr(os, "environ", leere)
    settings = FrontendSettings.from_env()
    assert settings.backend_grpc_target == "backend:50051"
    assert settings.grpc_timeout_seconds == 2.0
    assert settings.mq_timeout_ms == 5000
    assert settings.redis_url is None
    assert settings.redis_host == "mq"
    assert settings.redis_port == 6379
    assert settings.redis_password == ""
    assert settings.redis_max_connections >= 32
    assert settings.otel_traces_url == "https://otel-collector:4318/v1/traces"
    assert settings.otel_metrics_url == "https://otel-collector:4318/v1/metrics"
    assert settings.otel_logs_url == "https://otel-collector:4318/v1/logs"
    assert settings.otlp_ca_cert_file is None
    assert settings.otel_request_timeout_seconds == 5.0
    assert settings.otel_max_payload_bytes == 262144


@pytest.mark.parametrize(
    "roh", ["abc", "0", "65536", "-1"], ids=["text", "null", "zu-gross", "negativ"]
)
def test_from_env_ungueltiger_redis_port(monkeypatch: pytest.MonkeyPatch, roh: str) -> None:
    """Ungültige REDIS_PORT-Werte lösen ValueError mit exakter deutscher Meldung aus."""
    monkeypatch.setattr(os, "environ", {"REDIS_PORT": roh})
    with pytest.raises(ValueError) as excinfo:
        FrontendSettings.from_env()
    assert str(excinfo.value) == "REDIS_PORT muss eine Ganzzahl von 1 bis 65535 sein."


@pytest.mark.parametrize(
    ("variable", "roh"),
    [
        ("MQ_TIMEOUT_MS", "0"),
        ("MQ_TIMEOUT_MS", "abc"),
        ("REDIS_MAX_CONNECTIONS", "-1"),
        ("OTEL_MAX_PAYLOAD_BYTES", "abc"),
    ],
    ids=["mq-null", "mq-text", "redis-negativ", "payload-text"],
)
def test_from_env_ungueltige_neue_ganzzahl(
    monkeypatch: pytest.MonkeyPatch, variable: str, roh: str
) -> None:
    """Nicht-positive Ganzzahlen der neuen Parameter melden den Variablennamen."""
    monkeypatch.setattr(os, "environ", {variable: roh})
    with pytest.raises(ValueError) as excinfo:
        FrontendSettings.from_env()
    assert str(excinfo.value) == f"{variable} muss eine Ganzzahl größer oder gleich 1 sein."


@pytest.mark.parametrize(
    ("variable", "roh"),
    [
        ("GRPC_TIMEOUT", "abc"),
        ("GRPC_TIMEOUT", "0"),
        ("GRPC_TIMEOUT", "-1.5"),
        ("OTEL_REQUEST_TIMEOUT", "0"),
    ],
    ids=["grpc-text", "grpc-null", "grpc-negativ", "otel-null"],
)
def test_from_env_ungueltige_neue_zahl(
    monkeypatch: pytest.MonkeyPatch, variable: str, roh: str
) -> None:
    """Nicht-positive Zahlen der neuen Zeitlimits melden den Variablennamen."""
    monkeypatch.setattr(os, "environ", {variable: roh})
    with pytest.raises(ValueError) as excinfo:
        FrontendSettings.from_env()
    assert str(excinfo.value) == f"{variable} muss eine positive Zahl sein."
