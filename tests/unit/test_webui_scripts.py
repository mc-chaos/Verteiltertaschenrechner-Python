#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_webui_scripts.py
# Testing: pytest tests/unit/test_webui_scripts.py
# Frameworks: ruff, pytest

"""Vertragstests für app.js und otel-browser.js (TASK-62, RED vor Implementierung).

Statische Text-/Regex-Assertions auf den JS-Quelltext: Endpunkte, CSRF,
Fehlermeldungen wortgleich, Null-Divisor-Validierung, Historien-Rendering,
OTLP-JSON-Vertrag und Best-Effort-Telemetrie. Keine internen Funktionsnamen
erzwingen; nur Vertrags-Token (Endpunkte, Header, Felder, Klassen, Meldungen).
"""

from __future__ import annotations

import re
from typing import Final

import pytest

from tests.unit.webui_contract_helpers import fehlende_token, lies_webui_datei

APP_PFAD: Final[str] = "services/webui/static/app.js"
OTEL_PFAD: Final[str] = "services/webui/static/otel-browser.js"
API_ENDPUNKTE: Final[tuple[str, ...]] = (
    "/api/session",
    "/api/login",
    "/api/logout",
    "/api/calculate",
    "/api/history",
    "/api/admin/users",
)
FEHLER_STATUS: Final[tuple[str, ...]] = ("401", "403", "422", "429", "502", "503", "504")
RECORD_KLASSEN: Final[tuple[str, ...]] = (
    "record-row",
    "record-time",
    "record-expression",
    "record-result",
    "records-empty",
)


@pytest.mark.parametrize("endpunkt", API_ENDPUNKTE)
def test_app_js_api_endpunkte(endpunkt: str) -> None:
    """app.js spricht alle Browser-API-Endpunkte des Frontend-BFF an."""
    assert endpunkt in lies_webui_datei(APP_PFAD)


def test_app_js_admin_detailpfad() -> None:
    """PATCH/DELETE zielen auf /api/admin/users/<id> (Template oder Konkatenation)."""
    js = lies_webui_datei(APP_PFAD)
    assert "PATCH" in js and "DELETE" in js
    assert re.search(r"/api/admin/users/\$\{", js) or re.search(
        r"/api/admin/users/[\"']\s*\+", js
    ), "Dynamischer Admin-Detailpfad fehlt."


def test_app_js_csrf_cookie_und_header() -> None:
    """app.js liest calc_csrf und sendet X-CSRF-Token bei schreibenden Requests."""
    js = lies_webui_datei(APP_PFAD)
    fehlend = fehlende_token(js, ("calc_csrf", "X-CSRF-Token"))
    assert not fehlend, f"CSRF-Vertrag unvollständig: {fehlend}"


@pytest.mark.parametrize("verboten", ["localStorage", "sessionStorage", "calc_session"])
def test_js_keine_storage_kein_session_cookie(verboten: str) -> None:
    """Kein Web-Storage und kein Zugriff auf das Session-Cookie in beiden Skripten."""
    for pfad in (APP_PFAD, OTEL_PFAD):
        assert verboten not in lies_webui_datei(pfad), f"{verboten} in {pfad}"


def test_app_js_login_body_und_meldung() -> None:
    """Login sendet username/password und zeigt die einheitliche Fehlermeldung."""
    js = lies_webui_datei(APP_PFAD)
    fehlend = fehlende_token(js, ("username", "password", "Anmeldung fehlgeschlagen."))
    assert not fehlend, f"Login-Vertrag unvollständig: {fehlend}"


def test_app_js_null_divisor_meldung_und_aria_invalid() -> None:
    """Division durch null wird vorab mit wortgleicher Meldung blockiert."""
    js = lies_webui_datei(APP_PFAD)
    fehlend = fehlende_token(js, ("Null ist als Divisor nicht erlaubt.", "aria-invalid"))
    assert not fehlend, f"Null-Divisor-Vertrag unvollständig: {fehlend}"


def test_app_js_komma_normalisierung() -> None:
    """Komma-Eingaben werden per replace zu Punkt normalisiert."""
    js = lies_webui_datei(APP_PFAD)
    assert re.search(r"replace\(\s*[\"'/],", js), "Komma→Punkt-Normalisierung fehlt."


def test_app_js_ladezustand() -> None:
    """Der Rechen-Request zeigt einen Ladezustand (disabled und aria-busy)."""
    js = lies_webui_datei(APP_PFAD)
    fehlend = fehlende_token(js, ("disabled", "aria-busy"))
    assert not fehlend, f"Ladezustand unvollständig: {fehlend}"


@pytest.mark.parametrize("status", FEHLER_STATUS)
def test_app_js_fehlerstatus_abgebildet(status: str) -> None:
    """Die Fehlerabbildung behandelt jeden vertraglichen HTTP-Status."""
    assert status in lies_webui_datei(APP_PFAD)


def test_app_js_retry_after_auswertung() -> None:
    """429/503 werten den Retry-After-Header aus."""
    assert re.search(r"retry-after", lies_webui_datei(APP_PFAD), re.IGNORECASE)


@pytest.mark.parametrize("klasse", RECORD_KLASSEN)
def test_app_js_record_klassen(klasse: str) -> None:
    """Historien-Zeilen und Leerzustand nutzen die vertraglichen Klassen/IDs."""
    assert klasse in lies_webui_datei(APP_PFAD)


def test_app_js_history_ohne_feste_kuerzung() -> None:
    """Die Historie rendert alle items; keine feste Kürzung auf 10 im Client."""
    assert not re.search(r"slice\(\s*0\s*,\s*10\s*\)", lies_webui_datei(APP_PFAD))


def test_app_js_time_element_und_de_locale() -> None:
    """Zeitstempel laufen über ein time-Element und de-DE-Formatierung."""
    js = lies_webui_datei(APP_PFAD)
    assert re.search(r"createElement\(\s*[\"']time[\"']|<time\b|\.dateTime", js)
    fehlend = fehlende_token(js, ("Intl.DateTimeFormat", "de-DE"))
    assert not fehlend, f"Zeitformatierung unvollständig: {fehlend}"


def test_app_js_rollenabhaengige_admin_ui() -> None:
    """Die Admin-UI hängt an der Rolle aus der Session-Antwort."""
    js = lies_webui_datei(APP_PFAD)
    fehlend = fehlende_token(js, ("role", "admin", "admin-view"))
    assert not fehlend, f"Rollenvertrag unvollständig: {fehlend}"


def test_otel_js_traceparent_erzeugung() -> None:
    """traceparent entsteht aus crypto.getRandomValues im Format 00-…-…-01."""
    js = lies_webui_datei(OTEL_PFAD)
    fehlend = fehlende_token(js, ("getRandomValues", "otel-traceparent", "00-", "-01"))
    assert not fehlend, f"traceparent-Vertrag unvollständig: {fehlend}"


def test_otel_js_fetch_header_traceparent() -> None:
    """fetch-Aufrufe setzen den traceparent-Header."""
    js = lies_webui_datei(OTEL_PFAD)
    fehlend = fehlende_token(js, ("traceparent", "headers"))
    assert not fehlend, f"Header-Vertrag unvollständig: {fehlend}"


def test_otel_js_traces_otlp_json() -> None:
    """Traces gehen als OTLP-JSON mit allen Span-Pflichtfeldern an /otel/v1/traces."""
    js = lies_webui_datei(OTEL_PFAD)
    fehlend = fehlende_token(
        js,
        (
            "/otel/v1/traces",
            "application/json",
            "resourceSpans",
            "scopeSpans",
            "spans",
            "traceId",
            "spanId",
            "name",
            "kind",
            "startTimeUnixNano",
            "endTimeUnixNano",
            "attributes",
            "status",
        ),
    )
    assert not fehlend, f"OTLP-Trace-Vertrag unvollständig: {fehlend}"


def test_otel_js_service_name() -> None:
    """Die Browser-Spans tragen service.name=calculator-webui-browser."""
    js = lies_webui_datei(OTEL_PFAD)
    fehlend = fehlende_token(js, ("service.name", "calculator-webui-browser"))
    assert not fehlend, f"Service-Name-Vertrag unvollständig: {fehlend}"


def test_otel_js_http_attribute() -> None:
    """Spans tragen die HTTP-Attribute Methode, Pfad und Statuscode."""
    js = lies_webui_datei(OTEL_PFAD)
    fehlend = fehlende_token(js, ("http.request.method", "url.path", "http.response.status_code"))
    assert not fehlend, f"HTTP-Attribut-Vertrag unvollständig: {fehlend}"


def test_otel_js_metriken_und_logs() -> None:
    """Metriken und Logs nutzen die eigenen Signalpfade und OTLP-JSON-Hüllen."""
    js = lies_webui_datei(OTEL_PFAD)
    fehlend = fehlende_token(
        js,
        (
            "/otel/v1/metrics",
            "webui.interaction.duration_ms",
            "/otel/v1/logs",
            "resourceLogs",
            "scopeLogs",
            "logRecords",
        ),
    )
    assert not fehlend, f"Metrik-/Log-Vertrag unvollständig: {fehlend}"


def test_otel_js_fehler_abgefangen() -> None:
    """Telemetrie ist Best-Effort: Fehler werden abgefangen, nie UI-blockierend."""
    assert re.search(r"\.catch\(|\bcatch\s*[({]", lies_webui_datei(OTEL_PFAD))
