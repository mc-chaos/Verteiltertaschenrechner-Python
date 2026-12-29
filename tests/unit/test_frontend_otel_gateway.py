#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_otel_gateway.py
# Testing: pytest tests/unit/test_frontend_otel_gateway.py
# Frameworks: ruff, pytest, httpx, pyjwt

"""Unit-Tests für das OTel-Gateway des Frontend-BFF (TASK-61).

Geprüft werden die Content-Type-, Content-Length- und Größenlimit-Prüfungen
sowie die Weiterleitung je Signal (Ziel-URL, POST, Body, Content-Type,
Bearer-Token mit aud=otlp-collector) und die unveränderte Durchreichung der
Collector-Antwort. httpx läuft über eine benannte Attrappe ohne Netzwerk.
"""

from __future__ import annotations

from typing import Final, cast

import httpx
import jwt
import pytest

from services.frontend import otel_gateway as otel_gateway_modul
from services.frontend.auth.sessions import SessionIdentity
from services.frontend.otel_gateway import (
    OtelGateway,
    OtelGatewayError,
    OtelSignal,
    exceeds_payload_limit,
    is_supported_content_type,
    is_valid_content_length,
)
from tests.unit.frontend_calc_fakes import CSRF_W, FakeProtokollIssuer
from tests.unit.frontend_io_fakes import (
    FakeHttpxAntwort,
    FakeHttpxClientFactory,
    HttpxProtokoll,
)

TRACES_URL: Final[str] = "https://collector.test:4318/v1/traces"
METRICS_URL: Final[str] = "https://collector.test:4318/v1/metrics"
LOGS_URL: Final[str] = "https://collector.test:4318/v1/logs"
SITZUNG: Final[SessionIdentity] = SessionIdentity(2, "user1", "user", CSRF_W)


def _patche_httpx(monkeypatch: pytest.MonkeyPatch, protokoll: HttpxProtokoll) -> None:
    """Ersetzt httpx.AsyncClient global und im Gateway-Modul (falls importiert)."""
    factory = FakeHttpxClientFactory(protokoll)
    monkeypatch.setattr(httpx, "AsyncClient", factory)
    monkeypatch.setattr(otel_gateway_modul, "AsyncClient", factory, raising=False)


def _baue_gateway(issuer: FakeProtokollIssuer) -> OtelGateway:
    """Baut das Gateway mit den Test-Endpunkten."""
    return OtelGateway(issuer, traces_url=TRACES_URL, metrics_url=METRICS_URL, logs_url=LOGS_URL)


@pytest.mark.parametrize(
    "content_type",
    [
        "application/json",
        "application/x-protobuf",
        "application/json; charset=utf-8",
        "application/x-protobuf; charset=utf-8",
        "APPLICATION/JSON",
        "Application/X-Protobuf",
    ],
    ids=["json", "protobuf", "json-charset", "protobuf-charset", "gross-json", "mixed-protobuf"],
)
def test_is_supported_content_type_erlaubt(content_type: str) -> None:
    """json und protobuf sind erlaubt, auch mit Parametern und Großschreibung."""
    assert is_supported_content_type(content_type) is True


@pytest.mark.parametrize(
    "content_type",
    [None, "", "text/plain", "application/xml", "application/jsonp"],
    ids=["none", "leer", "text", "xml", "jsonp"],
)
def test_is_supported_content_type_verboten(content_type: str | None) -> None:
    """Fehlende, leere und andere Content-Types sind nicht erlaubt."""
    assert is_supported_content_type(content_type) is False


@pytest.mark.parametrize("wert", [None, "", "0", "123"], ids=["none", "leer", "null", "zahl"])
def test_is_valid_content_length_gueltig(wert: str | None) -> None:
    """Fehlender, leerer und ganzzahliger nicht-negativer Content-Length gilt."""
    assert is_valid_content_length(wert) is True


@pytest.mark.parametrize(
    "wert", ["-1", "abc", "1.5", "12x"], ids=["negativ", "text", "dezimal", "gemischt"]
)
def test_is_valid_content_length_ungueltig(wert: str) -> None:
    """Negative und nicht-ganzzahlige Content-Length-Werte sind ungültig."""
    assert is_valid_content_length(wert) is False


@pytest.mark.parametrize(
    ("groesse", "limit", "erwartet"),
    [(11, 10, True), (10, 10, False), (0, 10, False)],
    ids=["darueber", "genau", "leer"],
)
def test_exceeds_payload_limit(groesse: int, limit: int, erwartet: bool) -> None:
    """Nur eine Größe strikt über dem Limit überschreitet es."""
    assert exceeds_payload_limit(groesse, limit) is erwartet


async def test_forward_traces_url_body_header_und_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """traces geht per POST an die Traces-URL mit Bearer aud=otlp-collector."""
    protokoll = HttpxProtokoll()
    _patche_httpx(monkeypatch, protokoll)
    issuer = FakeProtokollIssuer()
    ergebnis = await _baue_gateway(issuer).forward(
        "traces", b"payload", "application/x-protobuf", SITZUNG
    )
    assert len(protokoll.aufrufe) == 1
    aufruf = protokoll.aufrufe[0]
    assert aufruf.methode == "POST"
    assert aufruf.url == TRACES_URL
    assert aufruf.body == b"payload"
    assert aufruf.headers["content-type"] == "application/x-protobuf"
    authorization = aufruf.headers["authorization"]
    assert authorization.startswith("Bearer ")
    claims = cast(
        "dict[str, object]", jwt.decode(authorization[7:], options={"verify_signature": False})
    )
    assert claims["aud"] == "otlp-collector"
    assert claims["sub"] == "2"
    assert claims["name"] == "user1"
    assert claims["role"] == "user"
    assert claims["typ"] == "at+jwt"
    assert claims["iss"] == issuer.issuer
    assert ergebnis.status_code == 200
    assert ergebnis.body == b"{}"
    assert ergebnis.content_encoding is None


@pytest.mark.parametrize(
    ("signal", "url"), [("metrics", METRICS_URL), ("logs", LOGS_URL)], ids=["metrics", "logs"]
)
async def test_forward_signal_ziel_url(
    monkeypatch: pytest.MonkeyPatch, signal: OtelSignal, url: str
) -> None:
    """metrics und logs gehen an ihre jeweilige Collector-URL."""
    protokoll = HttpxProtokoll()
    _patche_httpx(monkeypatch, protokoll)
    gateway = _baue_gateway(FakeProtokollIssuer())
    await gateway.forward(signal, b"p", "application/json", SITZUNG)
    assert protokoll.aufrufe[0].url == url


@pytest.mark.parametrize(
    ("status", "encoding"),
    [(202, "gzip"), (400, None), (503, "br")],
    ids=["202-gzip", "400-ohne", "503-br"],
)
async def test_forward_reicht_antwort_unveraendert_durch(
    monkeypatch: pytest.MonkeyPatch, status: int, encoding: str | None
) -> None:
    """Status, Body und Content-Encoding des Collectors werden durchgereicht."""
    headers = {"Content-Encoding": encoding} if encoding is not None else {}
    protokoll = HttpxProtokoll(antwort=FakeHttpxAntwort(status, b"antwort-koerper", headers))
    _patche_httpx(monkeypatch, protokoll)
    ergebnis = await _baue_gateway(FakeProtokollIssuer()).forward(
        "logs", b"p", "application/json", SITZUNG
    )
    assert ergebnis.status_code == status
    assert ergebnis.body == b"antwort-koerper"
    assert ergebnis.content_encoding == encoding


@pytest.mark.parametrize(
    "fehler",
    [httpx.ConnectError("Verbindung fehlgeschlagen."), httpx.ReadTimeout("Zeitlimit erreicht.")],
    ids=["connect", "timeout"],
)
async def test_forward_httpx_fehler_ist_gateway_fehler(
    monkeypatch: pytest.MonkeyPatch, fehler: Exception
) -> None:
    """httpx-Transportfehler werden OtelGatewayError."""
    protokoll = HttpxProtokoll(fehler=fehler)
    _patche_httpx(monkeypatch, protokoll)
    with pytest.raises(OtelGatewayError):
        await _baue_gateway(FakeProtokollIssuer()).forward(
            "traces", b"p", "application/json", SITZUNG
        )
