#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_otel_api.py
# Testing: pytest tests/unit/test_frontend_otel_api.py
# Frameworks: ruff, pytest, fastapi, httpx

"""Unit-Tests für die OTel-Ingest-Pfade des Frontend-BFF (TASK-61).

Geprüft werden Session-Pflicht ohne CSRF, Content-Type-/Content-Length-/
Größenlimit-Prüfungen, die unveränderte Durchreichung der Gateway-Antwort,
das Minting-Rate-Limit (30/60 s pro Nutzer) und die 404/405-Ränder. Alles
über benannte Fakes und ASGITransport ohne Netz oder Collector.
"""

from __future__ import annotations

import gzip
from typing import Final

import pytest

from services.frontend.auth_api import NOT_AUTHENTICATED_DETAIL, SESSION_COOKIE_NAME
from services.frontend.config import FrontendSettings
from services.frontend.otel_gateway import OtelForwardResult, OtelGatewayError
from tests.unit.frontend_calc_fakes import (
    ROH_ID,
    ROH_ID_ZWEIT,
    USER_IDENT,
    ZWEIT_IDENT,
    BerechnungsUmgebung,
    FakeOtelGateway,
    app_ohne_dienst,
    client_fuer,
)

SIGNALE: Final[tuple[str, ...]] = ("traces", "metrics", "logs")
JSON_KOPF: Final[dict[str, str]] = {"Content-Type": "application/json"}
OTLP_BODY: Final[bytes] = b'{"resourceSpans": []}'


@pytest.mark.parametrize("signal", SIGNALE)
async def test_otel_ohne_session_401(signal: str) -> None:
    """Ohne Session antworten alle drei Ingest-Pfade mit 401."""
    umg = BerechnungsUmgebung(identitaet=None)
    async with umg.client as client:
        antwort = await client.post(f"/otel/v1/{signal}", content=OTLP_BODY, headers=JSON_KOPF)
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": NOT_AUTHENTICATED_DETAIL}
    assert umg.gateway.aufrufe == []


@pytest.mark.parametrize("signal", SIGNALE)
async def test_otel_ohne_csrf_token_erlaubt(signal: str) -> None:
    """Mit gültiger Session ist kein CSRF-Token nötig; das Signal wird weitergeleitet."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.post(f"/otel/v1/{signal}", content=OTLP_BODY, headers=JSON_KOPF)
    assert antwort.status_code == 200
    assert len(umg.gateway.aufrufe) == 1
    aufruf = umg.gateway.aufrufe[0]
    assert aufruf.signal == signal
    assert aufruf.body == OTLP_BODY
    assert aufruf.session == USER_IDENT


@pytest.mark.parametrize(
    ("content_type", "basis"),
    [
        ("application/json", "application/json"),
        ("application/x-protobuf", "application/x-protobuf"),
        ("application/json; charset=utf-8", "application/json"),
        ("application/x-protobuf; charset=utf-8", "application/x-protobuf"),
        ("APPLICATION/JSON", "application/json"),
    ],
    ids=["json", "protobuf", "json-charset", "protobuf-charset", "gross-json"],
)
async def test_otel_erlaubte_content_types(content_type: str, basis: str) -> None:
    """json und protobuf werden auch mit Parametern und Großschreibung angenommen."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.post(
            "/otel/v1/traces", content=OTLP_BODY, headers={"Content-Type": content_type}
        )
    assert antwort.status_code == 200
    weitergegeben = umg.gateway.aufrufe[0].content_type
    assert weitergegeben.split(";")[0].strip().lower() == basis


@pytest.mark.parametrize(
    "content_type", ["text/plain", "application/xml", None], ids=["text", "xml", "fehlt"]
)
async def test_otel_falscher_content_type_415(content_type: str | None) -> None:
    """Andere oder fehlende Content-Types werden mit 415 abgewiesen."""
    umg = BerechnungsUmgebung()
    kopf = {"Content-Type": content_type} if content_type is not None else {}
    async with umg.client as client:
        antwort = await client.post("/otel/v1/traces", content=OTLP_BODY, headers=kopf)
    assert antwort.status_code == 415
    assert umg.gateway.aufrufe == []


@pytest.mark.parametrize("wert", ["abc", "-1"], ids=["text", "negativ"])
async def test_otel_ungueltiger_content_length_400(wert: str) -> None:
    """Ungültiger oder negativer Content-Length wird mit 400 abgewiesen."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.post(
            "/otel/v1/traces",
            content=OTLP_BODY,
            headers={**JSON_KOPF, "Content-Length": wert},
        )
    assert antwort.status_code == 400
    assert umg.gateway.aufrufe == []


async def test_otel_payload_ueber_limit_413() -> None:
    """Ein Body über otel_max_payload_bytes wird mit 413 abgewiesen."""
    umg = BerechnungsUmgebung(settings=FrontendSettings(otel_max_payload_bytes=16))
    async with umg.client as client:
        antwort = await client.post("/otel/v1/traces", content=b"x" * 17, headers=JSON_KOPF)
    assert antwort.status_code == 413
    assert umg.gateway.aufrufe == []


async def test_otel_payload_genau_am_limit_erlaubt() -> None:
    """Ein Body exakt am Limit wird weitergeleitet."""
    umg = BerechnungsUmgebung(settings=FrontendSettings(otel_max_payload_bytes=16))
    async with umg.client as client:
        antwort = await client.post("/otel/v1/traces", content=b"x" * 16, headers=JSON_KOPF)
    assert antwort.status_code == 200
    assert umg.gateway.aufrufe[0].body == b"x" * 16


async def test_otel_reicht_status_body_encoding_durch() -> None:
    """Status, Body und Content-Encoding des Gateways werden unverändert durchgereicht."""
    # Der Body muss echt gzip-komprimiert sein: httpx dekodiert Content-Encoding gzip.
    umg = BerechnungsUmgebung(
        gateway=FakeOtelGateway(ergebnis=OtelForwardResult(202, gzip.compress(b"teil"), "gzip"))
    )
    async with umg.client as client:
        antwort = await client.post("/otel/v1/logs", content=OTLP_BODY, headers=JSON_KOPF)
    assert antwort.status_code == 202
    assert antwort.content == b"teil"
    assert antwort.headers["content-encoding"] == "gzip"
    assert umg.gateway.aufrufe[0].body == OTLP_BODY
    assert umg.gateway.aufrufe[0].content_type == "application/json"


async def test_otel_gateway_fehler_502_ohne_interne_details() -> None:
    """Ein nicht erreichbarer Collector wird 502 ohne interne Meldung."""
    umg = BerechnungsUmgebung(gateway=FakeOtelGateway(fehler=OtelGatewayError("collector-weg")))
    async with umg.client as client:
        antwort = await client.post("/otel/v1/traces", content=OTLP_BODY, headers=JSON_KOPF)
    assert antwort.status_code == 502
    assert "collector-weg" not in antwort.text


async def test_otel_ohne_gateway_502() -> None:
    """Ohne injiziertes Gateway antworten die Ingest-Pfade mit 502."""
    async with client_fuer(app_ohne_dienst("otel_gateway")) as client:
        antwort = await client.post("/otel/v1/traces", content=OTLP_BODY, headers=JSON_KOPF)
    assert antwort.status_code == 502


async def test_otel_minting_rate_limit_30_je_60s() -> None:
    """Nach 30 Mints folgt 429 mit Retry-After; ein anderer Nutzer bleibt frei."""
    umg = BerechnungsUmgebung(sitzungen={ROH_ID: USER_IDENT, ROH_ID_ZWEIT: ZWEIT_IDENT})
    async with umg.client as client:
        for _ in range(30):
            antwort = await client.post("/otel/v1/traces", content=OTLP_BODY, headers=JSON_KOPF)
            assert antwort.status_code == 200
        antwort = await client.post("/otel/v1/traces", content=OTLP_BODY, headers=JSON_KOPF)
        assert antwort.status_code == 429
        assert 1 <= int(antwort.headers["retry-after"]) <= 60
        client.cookies.set(SESSION_COOKIE_NAME, ROH_ID_ZWEIT)
        frei = await client.post("/otel/v1/traces", content=OTLP_BODY, headers=JSON_KOPF)
        assert frei.status_code == 200


@pytest.mark.parametrize(
    "pfad", ["/otel/v1/unknown", "/otel/foo"], ids=["unbekanntes-signal", "anderer-pfad"]
)
async def test_otel_andere_pfade_404(pfad: str) -> None:
    """Andere Pfade unter /otel/ bleiben unregistriert und liefern 404."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.post(pfad, content=OTLP_BODY, headers=JSON_KOPF)
    assert antwort.status_code == 404


async def test_otel_get_auf_ingest_pfad_405() -> None:
    """GET auf einen Ingest-Pfad liefert 405."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.get("/otel/v1/traces")
    assert antwort.status_code == 405
