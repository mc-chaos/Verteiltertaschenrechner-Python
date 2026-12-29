#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_runtime_wiring.py
# Testing: pytest tests/unit/test_frontend_runtime_wiring.py
# Frameworks: ruff, pytest, fastapi, httpx, grpcio, redis, asyncpg

"""Unit-Tests für die Laufzeit-Verdrahtung von create_frontend_app (TASK-61, Lücke B).

Fehlt ein injizierter Dienst, muss der Lifespan ihn aus den Settings bauen:
BackendGrpcClient, OtelGateway, ResultStreamReader (redis.asyncio.from_url,
Shutdown aclose) und PostgresRecentCalculationsReader (DB-Pool). Geprüft über
expliziten Lifespan und ASGITransport mit benannten Fakes ohne Netz/DB/Redis.
Hinweis an Smith: redis.asyncio.from_url muss lazy bleiben (kein Connect beim
Bau), damit test_pool_bau_nutzt_vollstaendige_dsn ohne Redis-Patch grün bleibt.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from types import TracebackType
from typing import Final
from urllib.parse import quote
from uuid import UUID

import asyncpg  # pyright: ignore[reportMissingTypeStubs]
import grpc
import httpx
import pytest
import redis.asyncio as redis_asyncio
from fastapi import FastAPI
from redis.asyncio.connection import parse_url

from services.frontend import app as app_modul
from services.frontend import grpc_client as grpc_client_modul
from services.frontend import otel_gateway as otel_gateway_modul
from services.frontend.app import create_frontend_app
from services.frontend.auth_api import SESSION_COOKIE_NAME
from services.frontend.config import FrontendSettings
from services.frontend.grpc_client import BackendGrpcClientProtocol
from services.frontend.mq_reader import ResultStreamReaderProtocol
from services.frontend.otel_gateway import OtelGatewayProtocol
from services.frontend.recent_records import RecentCalculationsReaderProtocol
from tests.unit.frontend_calc_fakes import (
    CALC_BODY,
    CSRF_KOPF,
    ROH_ID,
    USER_IDENT,
    FakeBackendGrpc,
    FakeLeereAdmin,
    FakeLeereNutzer,
    FakeOtelGateway,
    FakeProtokollIssuer,
    FakeRecentCalculations,
    FakeResultStream,
    FakeSitzungsTresor,
    FakeZustandsPruefer,
)
from tests.unit.frontend_io_fakes import (
    FakeGrpcKanal,
    FakeHttpxClientFactory,
    FakeKanalFactory,
    HttpxProtokoll,
)

UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
SUBMIT_METHODE: Final[str] = "/calculator.CalculatorService/SubmitCalculation"
OK_STREAM_ANTWORT: Final[list[tuple[bytes, list[tuple[bytes, dict[bytes, bytes]]]]]] = [
    (
        b"calc:result:" + UUID_BEISPIEL.encode("utf-8"),
        [
            (
                b"1700000000000-0",
                {
                    b"status": b"ok",
                    b"calculation_id": UUID_BEISPIEL.encode("utf-8"),
                    b"operand_a": b"12.5",
                    b"operator": b"+",
                    b"operand_b": b"4",
                    b"result": b"16.5",
                    b"created_at": b"2026-12-28T10:00:00Z",
                    b"traceparent": b"00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
                },
            )
        ],
    )
]


def _baue_app(
    *,
    settings: FrontendSettings | None = None,
    grpc_client: BackendGrpcClientProtocol | None = None,
    result_reader: ResultStreamReaderProtocol | None = None,
    recent_reader: RecentCalculationsReaderProtocol | None = None,
    otel_gateway: OtelGatewayProtocol | None = None,
) -> FastAPI:
    """Baut die App mit injizierte Auth-Fakes; die neuen Dienste bleiben optional."""
    return create_frontend_app(
        settings=settings if settings is not None else FrontendSettings(),
        user_repository=FakeLeereNutzer(),
        admin_repository=FakeLeereAdmin(),
        session_store=FakeSitzungsTresor({ROH_ID: USER_IDENT}),
        token_issuer=FakeProtokollIssuer(),
        health_probe=FakeZustandsPruefer(),
        grpc_client=grpc_client,
        result_reader=result_reader,
        recent_reader=recent_reader,
        otel_gateway=otel_gateway,
    )


def _client_mit_session(app: FastAPI) -> httpx.AsyncClient:
    """Baut einen netzfreien ASGI-Client mit gültigem Session-Cookie."""
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    client.cookies.set(SESSION_COOKIE_NAME, ROH_ID)
    return client


async def test_default_grpc_client_aus_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne injizierten gRPC-Client baut der Lifespan ihn aus den Settings."""
    settings = FrontendSettings(backend_grpc_target="backend-test:50099", grpc_timeout_seconds=3.5)
    kanal = FakeGrpcKanal(echo_id=True)
    factory = FakeKanalFactory(kanal)
    monkeypatch.setattr(grpc.aio, "insecure_channel", factory)
    monkeypatch.setattr(grpc_client_modul, "insecure_channel", factory, raising=False)
    app = _baue_app(
        settings=settings,
        result_reader=FakeResultStream(),
        recent_reader=FakeRecentCalculations(),
        otel_gateway=FakeOtelGateway(),
    )
    async with app.router.lifespan_context(app), _client_mit_session(app) as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 200
    assert antwort.json()["result"] == "16.5"
    assert factory.ziele == ["backend-test:50099"]
    assert len(kanal.aufrufe) == 1
    assert kanal.aufrufe[0].methode == SUBMIT_METHODE
    assert kanal.aufrufe[0].timeout == 3.5


async def test_default_otel_gateway_aus_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne injiziertes Gateway baut der Lifespan es mit den OTel-URLs der Settings."""
    settings = FrontendSettings(otel_traces_url="https://collector.test:4318/v1/traces")
    app = _baue_app(
        settings=settings,
        grpc_client=FakeBackendGrpc(),
        result_reader=FakeResultStream(),
        recent_reader=FakeRecentCalculations(),
    )
    # Der echte Testclient entsteht vor dem Patch, damit nur das Gateway die Attrappe nutzt.
    client = _client_mit_session(app)
    protokoll = HttpxProtokoll()
    factory = FakeHttpxClientFactory(protokoll)
    monkeypatch.setattr(httpx, "AsyncClient", factory)
    monkeypatch.setattr(otel_gateway_modul, "AsyncClient", factory, raising=False)
    async with app.router.lifespan_context(app), client:
        antwort = await client.post(
            "/otel/v1/traces", content=b"{}", headers={"Content-Type": "application/json"}
        )
    assert antwort.status_code == 200
    assert len(protokoll.aufrufe) == 1
    assert protokoll.aufrufe[0].methode == "POST"
    assert protokoll.aufrufe[0].url == "https://collector.test:4318/v1/traces"


@dataclass(frozen=True)
class RedisFromUrlAufruf:
    """Ein protokollierter redis.asyncio.from_url-Aufruf."""

    url: str
    kwargs: dict[str, object]


@dataclass(frozen=True)
class RedisXreadAufruf:
    """Ein protokollierter xread-Aufruf des Fake-Redis."""

    streams: dict[str, str]
    count: int | None
    block: int | None


class FakeRedisClient:
    """Benannter Redis-Client: liefert einen ok-Payload und zählt aclose."""

    def __init__(self) -> None:
        """Initialisiert den Client mit leeren Protokollen."""
        self.xread_aufrufe: list[RedisXreadAufruf] = []
        self.aclose_aufrufe = 0

    async def xread(
        self,
        streams: Mapping[str, str],
        *,
        count: int | None = None,
        block: int | None = None,
    ) -> object:
        """Protokolliert den Aufruf und liefert den Erfolgs-Payload."""
        self.xread_aufrufe.append(RedisXreadAufruf(dict(streams), count, block))
        return OK_STREAM_ANTWORT

    async def aclose(self) -> None:
        """Zählt das Schließen."""
        self.aclose_aufrufe += 1


class FakeRedisFactory:
    """Benannte Factory: ersetzt redis.asyncio.from_url protokollierend."""

    def __init__(self, client: FakeRedisClient) -> None:
        """Initialisiert die Factory mit dem Client und dem Aufrufprotokoll."""
        self.client = client
        self.aufrufe: list[RedisFromUrlAufruf] = []

    def __call__(self, url: str, **kwargs: object) -> FakeRedisClient:
        """Protokolliert URL und Kwargs und liefert den Client."""
        self.aufrufe.append(RedisFromUrlAufruf(url, kwargs))
        return self.client


def _patche_redis(monkeypatch: pytest.MonkeyPatch, factory: FakeRedisFactory) -> None:
    """Ersetzt from_url im redis-Modul und im App-Modul (falls importiert)."""
    monkeypatch.setattr(redis_asyncio, "from_url", factory)
    monkeypatch.setattr(app_modul, "from_url", factory, raising=False)


async def test_default_result_reader_aus_redis_url(monkeypatch: pytest.MonkeyPatch) -> None:
    """Gesetzte REDIS_URL wird mit Poolgröße gereicht; Shutdown schließt den Client."""
    gesetzte_url = "redis://:" + "rd-pw@" + "mq-test:6380/0"
    settings = FrontendSettings(redis_url=gesetzte_url, redis_max_connections=64, mq_timeout_ms=250)
    redis_client = FakeRedisClient()
    factory = FakeRedisFactory(redis_client)
    _patche_redis(monkeypatch, factory)
    app = _baue_app(
        settings=settings,
        grpc_client=FakeBackendGrpc(),
        recent_reader=FakeRecentCalculations(),
        otel_gateway=FakeOtelGateway(),
    )
    async with app.router.lifespan_context(app):
        async with _client_mit_session(app) as client:
            antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
        assert antwort.status_code == 200
        assert antwort.json()["result"] == "16.5"
        assert len(factory.aufrufe) == 1
        assert factory.aufrufe[0].url == gesetzte_url
        assert factory.aufrufe[0].kwargs.get("max_connections") == 64
        assert len(redis_client.xread_aufrufe) == 1
        xread = redis_client.xread_aufrufe[0]
        assert xread.count == 1
        assert xread.block == 250
        schluessel = next(iter(xread.streams))
        assert schluessel.startswith("calc:result:")
        suffix = schluessel.removeprefix("calc:result:")
        assert str(UUID(suffix)) == suffix
        assert xread.streams[schluessel] == "0-0"
    assert redis_client.aclose_aufrufe == 1


@pytest.mark.parametrize(
    ("rd", "erwarteter_userinfo"),
    [("rd:p@ss", ":rd%3Ap%40ss"), ("", "")],
    ids=["mit-passwort", "ohne-passwort"],
)
async def test_default_result_reader_host_port_dsn(
    monkeypatch: pytest.MonkeyPatch, rd: str, erwarteter_userinfo: str
) -> None:
    """Ohne REDIS_URL entsteht die DSN mit leerem Userinfo-Namen vor dem Passwort.

    F2: Das Passwort gehört hinter den Doppelpunkt (``redis://:<pw>@…``);
    ohne ihn parst redis-py den Wert als Benutzername und authentifiziert
    nicht. Die parse_url-Prüfung belegt Passwort und leeren Benutzernamen.
    """
    settings = FrontendSettings(
        redis_host="mq-test", redis_port=6380, redis_password=rd, redis_max_connections=48
    )
    erwartet = "redis://" + (erwarteter_userinfo + "@" if erwarteter_userinfo else "")
    erwartet += "mq-test:6380/0"
    assert quote(rd, safe="") == erwarteter_userinfo.removeprefix(":")
    redis_client = FakeRedisClient()
    factory = FakeRedisFactory(redis_client)
    _patche_redis(monkeypatch, factory)
    app = _baue_app(
        settings=settings,
        grpc_client=FakeBackendGrpc(),
        recent_reader=FakeRecentCalculations(),
        otel_gateway=FakeOtelGateway(),
    )
    async with app.router.lifespan_context(app), _client_mit_session(app) as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 200
    assert len(factory.aufrufe) == 1
    gebaut = factory.aufrufe[0].url
    assert gebaut == erwartet
    geparst = parse_url(gebaut)
    assert geparst.get("password") == (rd or None)
    assert not geparst.get("username")
    assert factory.aufrufe[0].kwargs.get("max_connections") == 48
    assert redis_client.aclose_aufrufe == 1


class FakeWiringTransaktion:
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


class FakeWiringVerbindung:
    """Benannte Verbindung: bedient Migrationen und die Historienabfrage."""

    def __init__(self, zeilen: list[dict[str, object]]) -> None:
        """Initialisiert die Verbindung mit den Historienzeilen."""
        self.zeilen = zeilen
        self.fetch_aufrufe: list[tuple[str, tuple[object, ...]]] = []

    async def fetchval(self, query: str, *args: object) -> object:
        """Keine gespeicherte Checksumme: jede Migration gilt als ausstehend."""
        return None

    async def execute(self, query: str, *args: object) -> object:
        """Führt Schein-SQL ohne Seiteneffekte aus."""
        return None

    def transaction(self) -> AbstractAsyncContextManager[None]:
        """Liefert den benannten Transaktions-Kontext."""
        return FakeWiringTransaktion()

    async def fetch(self, query: str, *args: object) -> list[dict[str, object]]:
        """Protokolliert die Historienabfrage und liefert die Zeilen."""
        self.fetch_aufrufe.append((query, args))
        return self.zeilen


class FakeWiringPoolKontext:
    """Benannter Pool-Kontext: leiht die Schein-Verbindung."""

    def __init__(self, verbindung: FakeWiringVerbindung) -> None:
        """Initialisiert den Kontext mit der Verbindung."""
        self._verbindung = verbindung

    async def __aenter__(self) -> FakeWiringVerbindung:
        """Leiht die Verbindung aus."""
        return self._verbindung

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        """Gibt die Verbindung zurück; Ausnahmen werden nicht verschluckt."""
        return False


class FakeWiringPool:
    """Benannter DB-Pool: leiht Schein-Verbindungen und protokolliert close."""

    def __init__(self, verbindung: FakeWiringVerbindung) -> None:
        """Initialisiert den Pool mit der Verbindung."""
        self._verbindung = verbindung
        self.geschlossen = False

    def acquire(self) -> AbstractAsyncContextManager[FakeWiringVerbindung]:
        """Entleiht die Schein-Verbindung."""
        return FakeWiringPoolKontext(self._verbindung)

    async def close(self) -> None:
        """Protokolliert das Schließen."""
        self.geschlossen = True


class FakeWiringCreatePool:
    """Benannte Attrappe für asyncpg.create_pool: zeichnet die Kwargs auf."""

    def __init__(self, pool: FakeWiringPool) -> None:
        """Initialisiert die Attrappe mit Pool und Aufrufprotokoll."""
        self.pool = pool
        self.aufrufe: list[dict[str, object]] = []

    async def __call__(self, **kwargs: object) -> FakeWiringPool:
        """Protokolliert die Kwargs und liefert den Schein-Pool."""
        self.aufrufe.append(kwargs)
        return self.pool


async def test_default_recent_reader_aus_db_pool(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne injizierten Historien-Leser baut der Lifespan den Pool und den Leser."""
    zeile: dict[str, object] = {
        "calculation_id": UUID(UUID_BEISPIEL),
        "operand_a": Decimal("12.5000000000"),
        "operator": "+",
        "operand_b": Decimal("4.0000000000"),
        "result": Decimal("16.5000000000"),
        "created_at": datetime(2026, 12, 28, 12, 0, tzinfo=UTC),
        "owner_sub": "2",
        "status": "done",
    }
    verbindung = FakeWiringVerbindung([zeile])
    pool = FakeWiringPool(verbindung)
    create_pool = FakeWiringCreatePool(pool)
    monkeypatch.setattr(asyncpg, "create_pool", create_pool)
    app = _baue_app(
        grpc_client=FakeBackendGrpc(),
        result_reader=FakeResultStream(),
        otel_gateway=FakeOtelGateway(),
    )
    async with app.router.lifespan_context(app):
        async with _client_mit_session(app) as client:
            antwort = await client.get("/api/history")
        assert antwort.status_code == 200
        assert antwort.json() == {
            "items": [
                {
                    "calculation_id": UUID_BEISPIEL,
                    "operand_a": "12.5",
                    "operator": "+",
                    "operand_b": "4",
                    "result": "16.5",
                    "created_at": "2026-12-28T12:00:00Z",
                }
            ]
        }
        assert len(verbindung.fetch_aufrufe) == 1
        _, parameter = verbindung.fetch_aufrufe[0]
        assert "2" in parameter
        assert 10 in parameter
    assert len(create_pool.aufrufe) == 1
    assert pool.geschlossen is True
