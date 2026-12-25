#!/usr/bin/env python3
# Linting: ruff check tests/e2e/test_stack_playwright.py
# Testing: CALC_RUN_E2E=1 pytest tests/e2e/test_stack_playwright.py
# Frameworks: ruff, pytest, playwright
"""Playwright-E2E-Test gegen den einzigen exponierten Loopback-Port.

Der Test wird nur mit ``CALC_RUN_E2E=1`` ausgeführt und erwartet einen
vollständig laufenden Stack unter ``https://localhost:<WEBUI_PORT>``. Vor jeder
Rechen-Interaktion meldet er sich über das SPA-Formular an; der Benutzername
stammt aus ``CALC_E2E_USERNAME`` (Default ``user1``), das Passwort aus
``SEED_USER1_PASSWORD`` - derselben Umgebung, aus der der Stack seine
Startnutzer seeded. Chromium startet headless mit
``/usr/bin/chromium-browser``; Profil und temporäre Artefakte liegen
ausschließlich unter ``<main-repo-root>/tmp/ce2e`` bzw.
``<main-repo-root>/tmp``.
"""

import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import time
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypedDict, cast
from urllib.parse import urlsplit
from urllib.request import urlopen

import pytest
from playwright.sync_api import (
    BrowserContext,
    Page,
    Request,
    Response,
    expect,
    sync_playwright,
)
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

GIT_ROOT = Path(__file__).resolve().parents[2]
TRACEPARENT_PATTERN = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-01")
# Die WebUI nutzt ein lokal erzeugtes, selbstsigniertes Zertifikat. Der
# Browser-Kontext setzt dafür ignore_https_errors; für direkte urllib-Aufrufe
# gilt derselbe Verzicht auf die Zertifikatsprüfung.
UNVERIFIED_TLS = ssl.create_default_context()
UNVERIFIED_TLS.check_hostname = False
UNVERIFIED_TLS.verify_mode = ssl.CERT_NONE


def _resolve_main_root() -> Path:
    """Löst die Haupt-Repository-Wurzel aus dem gemeinsamen Git-Verzeichnis auf.

    Returns:
        Elternverzeichnis des ``.git``-Verzeichnisses, also die Wurzel des
        Haupt-Checkouts (nicht des Worktrees).
    """
    completed = subprocess.run(
        ["git", "-C", str(GIT_ROOT), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
        check=True,
    )
    common_dir = Path(completed.stdout.strip())
    if not common_dir.is_absolute():
        common_dir = (GIT_ROOT / common_dir).resolve()
    return common_dir.parent


MAIN_ROOT = _resolve_main_root()
TMP_ROOT = MAIN_ROOT / "tmp"
CHROMIUM_PROFILE = TMP_ROOT / "ce2e"
DEFAULT_WEBUI_PORT = "8110"


def _base_url_from_environment(environ: Mapping[str, str]) -> str:
    """Löst die E2E-Basis-URL auf; ohne Override gilt der WebUI-Standardport.

    Args:
        environ: Umgebung mit optionalem ``CALC_E2E_BASE_URL`` und ``WEBUI_PORT``.

    Returns:
        Vollständige Basis-URL der WebUI.
    """
    return environ.get(
        "CALC_E2E_BASE_URL",
        f"https://localhost:{environ.get('WEBUI_PORT', DEFAULT_WEBUI_PORT)}",
    )


BASE_URL = _base_url_from_environment(os.environ)
CALCULATIONS = [
    ("2", "+", "3", "5"),
    ("9", "-", "4", "5"),
    ("6", "*", "7", "42"),
    ("8", "/", "2", "4"),
    ("0.1", "+", "0.2", "0.3"),
    ("10", "-", "12", "-2"),
    ("3", "*", "0", "0"),
    ("7", "/", "2", "3.5"),
    ("100", "+", "23", "123"),
    ("50", "-", "8", "42"),
    ("4", "*", "2.5", "10"),
    ("9", "/", "3", "3"),
]
ZERO_DIVISOR_MESSAGE = "Null ist als Divisor nicht erlaubt."
SEED_USERNAME_ENV = "CALC_E2E_USERNAME"
SEED_PASSWORD_ENV = "SEED_USER1_PASSWORD"
LOGIN_FAILED_HINT = "Anmeldung fehlgeschlagen"
SESSION_COOKIE = "calc_session"
CSRF_COOKIE = "calc_csrf"
# Ein Klick exportiert genau drei Browser-Spans (ui.calculate,
# calculator.calculate, records.load); abgesichert durch
# test_browser_otlp_spans_are_batched_per_interaction.
BROWSER_SPANS_PER_CALCULATION = 3
# Erwarteter Top-Level-Schlüssel je OTLP/HTTP-JSON-Signal.
OTLP_SIGNAL_PAYLOAD_KEYS = {
    "traces": "resourceSpans",
    "metrics": "resourceMetrics",
    "logs": "resourceLogs",
}
# Compose-Projektname des Stacks (siehe scripts/stack-up.sh). Nur Container
# dieses Projekts zählen; fremde Host-Prozesse auf denselben Ports sind
# irrelevant für die Frage, was der eigene Stack veröffentlicht.
STACK_COMPOSE_PROJECT = "verteilter-taschenrechner"
# BatchSpanProcessor der Anwendungs-SDKs exportiert standardmaessig alle 5 s;
# nach dem Schliessen des Browsers wartet der Test so lange auf den Flush.
OTEL_FLUSH_SECONDS = 6.0


class OtlpExport(TypedDict):
    """Ein beobachteter Browser-OTLP-Export samt Antwort des Gateways."""

    signal: str
    request_content_type: str
    body: str | None
    status: int


def _prepare_temporary_directories() -> None:
    """Setzt ``TMPDIR`` und XDG-Pfade auf das projektlokale ``tmp/``-Verzeichnis.

    ``TMPDIR`` wird relativ zum aktuellen Arbeitsverzeichnis gesetzt, zeigt
    physisch aber auf ``<main-repo-root>/tmp``. Chromium legt seinen
    Prozess-Singleton-Socket unter ``$TMPDIR/org.chromium.Chromium.*`` ab; der
    absolute Pfad waere zu lang fuer ``AF_UNIX``, der relative Pfad bleibt
    dagegen kurz und 100 % innerhalb von ``Verteilter-Taschenrechner-Python/tmp``.
    """
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    for name in ("xdg-cache", "xdg-config"):
        (TMP_ROOT / name).mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = os.path.relpath(TMP_ROOT, Path.cwd())
    os.environ["XDG_CACHE_HOME"] = str(TMP_ROOT / "xdg-cache")
    os.environ["XDG_CONFIG_HOME"] = str(TMP_ROOT / "xdg-config")
    shutil.rmtree(CHROMIUM_PROFILE, ignore_errors=True)
    CHROMIUM_PROFILE.mkdir(parents=True, exist_ok=True)


@pytest.fixture(scope="module")
def browser_context() -> Generator[BrowserContext, None, None]:
    """Startet Chromium headless einmal pro Modul statt je Test."""
    _prepare_temporary_directories()
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(CHROMIUM_PROFILE),
            executable_path="/usr/bin/chromium-browser",
            headless=True,
            ignore_https_errors=True,
            viewport={"width": 1280, "height": 900},
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-crash-reporter"],
        )
        try:
            yield context
        finally:
            context.close()


@pytest.fixture(autouse=True)
def _isolated_cookies(browser_context: BrowserContext) -> None:
    """Jeder Test beginnt wie bisher ohne Cookies des vorherigen Tests."""
    browser_context.clear_cookies()


@contextmanager
def _browser_page(context: BrowserContext) -> Generator[Page, None, None]:
    """Öffnet eine frische Seite im geteilten Modul-Kontext und schließt sie wieder."""
    page = context.new_page()
    try:
        yield page
    finally:
        page.close()


def _seed_credentials() -> tuple[str, str]:
    """Liest die Zugangsdaten eines Startnutzers aus der Umgebung.

    ``scripts/run-e2e.sh`` sourced ``config/local-secrets.conf``, in dem die
    Passwörter der Startnutzer als ``SEED_<NUTZER>_PASSWORD`` stehen. Ist kein
    Passwort gesetzt, seedet der Stack keinen Nutzer und eine Anmeldung ist
    nicht möglich.

    Returns:
        Tupel aus Benutzername (Standard ``user1``) und Passwort.
    """
    username = os.environ.get(SEED_USERNAME_ENV, "user1")
    password = os.environ.get(SEED_PASSWORD_ENV, "")
    if not password:
        pytest.fail(
            f"{SEED_PASSWORD_ENV} ist nicht gesetzt; ohne Seed-Passwort kann die "
            "SPA-Anmeldung nicht geprüft werden."
        )
    return username, password


def _cookie_values(page: Page) -> dict[str, str]:
    """Liefert alle Cookies der aktuellen Browser-Session als Name/Wert-Paare."""
    values: dict[str, str] = {}
    for cookie in page.context.cookies():
        name = cookie.get("name")
        if name is not None:
            values[name] = cookie.get("value", "")
    return values


def _login(page: Page, username: str, password: str) -> None:
    """Meldet sich über das SPA-Formular an und wartet auf die Rechenansicht.

    Die Historie wird direkt nach erfolgreichem Login geladen; ihre Antwort
    macht den Login-Erfolg deterministisch beobachtbar. Die Zugangsdaten
    werden nie ausgegeben.
    """
    page.locator("#login-view").wait_for(state="visible", timeout=15_000)
    page.fill("#login-username", username)
    page.fill("#login-password", password)
    try:
        with page.expect_response(
            lambda response: response.url.split("?", 1)[0].endswith("/api/history"),
            timeout=15_000,
        ):
            page.click("#login-submit")
    except PlaywrightTimeoutError:
        login_error = page.locator("#login-error")
        message = login_error.inner_text() if login_error.is_visible() else "keine Fehlermeldung"
        pytest.fail(f"SPA-Login fehlgeschlagen: {message}")
    page.locator("#app-view").wait_for(state="visible", timeout=15_000)
    # Die Historienliste ist bei leerer Historie bewusst versteckt; gewartet wird
    # nur auf das Ende des Ladevorgangs, nicht auf Sichtbarkeit.
    expect(page.locator("#records-body")).to_have_attribute("aria-busy", "false", timeout=15_000)


def _logout(page: Page) -> None:
    """Klickt „Abmelden“ und wartet auf die Rückkehr zur Anmeldung."""
    page.click("#logout-btn")
    page.locator("#login-view").wait_for(state="visible", timeout=15_000)
    page.locator("#app-view").wait_for(state="hidden", timeout=15_000)


def _browser_api_status(page: Page, method: str, path: str) -> int:
    """Ruft einen API-Pfad im Browser-Kontext auf und liefert den HTTP-Status."""
    return cast(
        int,
        page.evaluate(
            """async ([method, path]) => {
                const options = { method, credentials: 'same-origin' };
                if (method !== 'GET') {
                    options.headers = { 'Content-Type': 'application/json' };
                    options.body = JSON.stringify({
                        operand_a: '2', operator: '+', operand_b: '3',
                    });
                }
                const response = await fetch(path, options);
                return response.status;
            }""",
            [method, path],
        ),
    )


def _fetch_health() -> dict[str, Any]:
    """Liest ``/api/health`` über den einzigen exponierten Loopback-Port."""
    with urlopen(f"{BASE_URL}/api/health", timeout=5, context=UNVERIFIED_TLS) as response:
        return cast(dict[str, Any], json.loads(response.read().decode("utf-8")))


def _wait_for_healthy_stack(timeout: float = 30.0) -> dict[str, Any]:
    """Wartet bis Readiness und Collector-Health gemeldet werden."""
    deadline = time.monotonic() + timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        try:
            last = _fetch_health()
        except OSError:
            time.sleep(0.5)
            continue
        if last.get("status") == "ok" and last.get("collector_healthy") is True:
            return last
        time.sleep(0.5)
    return last


def _base_host_and_port() -> tuple[str, int]:
    """Liefert Host und Port des einzigen exponierten WebUI-Endpunkts."""
    parsed = urlsplit(BASE_URL)
    host = parsed.hostname or "localhost"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return host, port


def _host_port_is_open(host: str, port: int, timeout: float = 1.0) -> bool:
    """Meldet, ob am Host eine TCP-Verbindung zu ``host:port`` gelingt."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _stack_published_host_ports() -> set[int]:
    """Liest die am Host veröffentlichten Ports der eigenen Stack-Container.

    Fremde Prozesse auf denselben Ports werden bewusst ignoriert: Gefragt ist,
    welche Ports das Compose-Projekt ``STACK_COMPOSE_PROJECT`` selbst
    veröffentlicht, nicht ob irgendein Host-Prozess eine TCP-Verbindung
    annimmt.

    Returns:
        Menge der veröffentlichten Host-Ports.
    """
    listed = subprocess.run(
        [
            "podman",
            "ps",
            "--filter",
            f"label=io.podman.compose.project={STACK_COMPOSE_PROJECT}",
            "--format",
            "{{.Names}}",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    names = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
    assert names, (
        f"Keine Container des Compose-Projekts {STACK_COMPOSE_PROJECT} gefunden; läuft der Stack?"
    )

    ports: set[int] = set()
    for name in names:
        mapping = subprocess.run(
            ["podman", "port", name],
            capture_output=True,
            text=True,
            check=True,
        )
        for line in mapping.stdout.splitlines():
            _, _, host_mapping = line.partition("->")
            if not host_mapping:
                continue
            host_port = host_mapping.strip().rsplit(":", 1)[-1]
            if host_port.isdigit():
                ports.add(int(host_port))
    return ports


def _submit(page: Page, operand_a: str, operator: str, operand_b: str, result: str) -> None:
    """Füllt das Formular aus, sendet es und wartet auf das Ergebnis."""
    page.fill("#operand-a", operand_a)
    page.select_option("#operator", operator)
    page.fill("#operand-b", operand_b)
    page.click("#calculate-btn")
    expect(page.locator("#current-result")).to_have_text(result, timeout=15_000)
    expression = f"{operand_a} {operator} {operand_b}"
    newest_row = page.locator("#records-body li.record-row").first
    expect(newest_row).to_contain_text(expression, timeout=15_000)
    expect(newest_row).to_contain_text(f"= {result}", timeout=15_000)


def _record_rows(page: Page) -> list[str]:
    """Liefert den Text aller Historienzeilen im unteren Panel."""
    return [row.inner_text() for row in page.locator("#records-body li.record-row").all()]


def _trace_id_from_traceparent(traceparent: str) -> str | None:
    """Extrahiert die 32-stellige Trace-ID aus einem W3C-``traceparent``."""
    match = TRACEPARENT_PATTERN.fullmatch(traceparent)
    return match.group(1) if match is not None else None


def _install_request_recorder(page: Page) -> list[dict[str, str]]:
    """Zeichnet ``/api/``-Requests inklusive ``traceparent`` in Sende-Reihenfolge auf."""
    records: list[dict[str, str]] = []

    def record(request: Request) -> None:
        path = request.url.split("?", 1)[0]
        marker = "/api/"
        if marker not in path:
            return
        api_path = marker + path.rsplit(marker, 1)[-1]
        if api_path not in ("/api/history", "/api/calculate"):
            return
        records.append(
            {
                "method": request.method,
                "path": api_path,
                "traceparent": request.headers.get("traceparent", ""),
            }
        )

    page.on("request", record)
    return records


def _otlp_signal_of(path: str) -> str | None:
    """Liefert das OTLP-Signal eines ``/otel/v1/<signal>``-Pfads oder ``None``."""
    match = re.fullmatch(r"/otel/v1/(traces|metrics|logs)", path)
    return match.group(1) if match is not None else None


def _install_otlp_export_recorder(page: Page) -> list[OtlpExport]:
    """Zeichnet Browser-OTLP-Exports mit Payload, Content-Type und Antwortstatus auf."""
    exports: list[OtlpExport] = []

    def record(response: Response) -> None:
        request = response.request
        signal = _otlp_signal_of(urlsplit(request.url).path)
        if request.method != "POST" or signal is None:
            return
        exports.append(
            OtlpExport(
                signal=signal,
                request_content_type=request.headers.get("content-type", ""),
                body=request.post_data,
                status=response.status,
            )
        )

    page.on("response", record)
    return exports


def test_base_url_defaults_to_https_on_webui_port_8110() -> None:
    """Ohne ``WEBUI_PORT``/``CALC_E2E_BASE_URL`` zielt die E2E-Suite auf Port 8110."""
    assert _base_url_from_environment({}) == "https://localhost:8110"


@pytest.mark.e2e
def test_full_stack_ui_geometry_calculations_and_observability(
    browser_context: BrowserContext,
) -> None:
    """Prüft Health, Geometrie, Berechnungen, Nullschutz und Telemetrie im Browser."""
    username, password = _seed_credentials()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"
    assert health["collector_healthy"] is True

    # Ausgangsstand des kumulativen Span-Zaehlers. Alles, was bis zum Ende der
    # Interaktionen hinzukommt, stammt aus Seitenaufbau, Login, Historienladen
    # und den Berechnungen - nicht aus dem Health-Abruf selbst.
    spans_before = _fetch_health()["accepted_spans"]

    with _browser_page(browser_context) as page:
        requests = _install_request_recorder(page)
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
        _login(page, username, password)

        meta_content = page.locator('meta[name="otel-traceparent"]').get_attribute("content")
        assert meta_content is not None
        meta_match = TRACEPARENT_PATTERN.fullmatch(meta_content)
        assert meta_match is not None, f"Ungültiges Nginx-traceparent: {meta_content!r}"
        initial_trace_id = meta_match.group(1)

        initial_history = [item for item in requests if item["path"] == "/api/history"]
        assert initial_history, "Initialer /api/history-Request wurde nicht beobachtet"
        assert _trace_id_from_traceparent(initial_history[0]["traceparent"]) == initial_trace_id

        top_box = page.locator("#top-calculator-pane").bounding_box()
        bottom_box = page.locator("#bottom-records-pane").bounding_box()
        assert top_box is not None
        assert bottom_box is not None
        assert bottom_box["y"] >= top_box["y"] + top_box["height"] - 1

        for operand_a, operator, operand_b, result in CALCULATIONS:
            start_index = len(requests)
            _submit(page, operand_a, operator, operand_b, result)
            interaction = requests[start_index:]
            calculation_requests = [
                item for item in interaction if item["path"] == "/api/calculate"
            ]
            history_requests = [item for item in interaction if item["path"] == "/api/history"]
            assert len(calculation_requests) == 1
            assert len(history_requests) == 1
            calculation_trace_id = _trace_id_from_traceparent(
                calculation_requests[0]["traceparent"]
            )
            history_trace_id = _trace_id_from_traceparent(history_requests[0]["traceparent"])
            assert calculation_trace_id is not None
            assert calculation_trace_id == history_trace_id

        expect(page.locator("#records-body li.record-row")).to_have_count(10, timeout=15_000)
        rows = _record_rows(page)
        assert len(rows) == 10
        assert CALCULATIONS[-1][3] in rows[0]
        assert f"{CALCULATIONS[-1][0]} {CALCULATIONS[-1][1]} {CALCULATIONS[-1][2]}" in rows[0]
        time_elements = page.locator("#records-body li.record-row time.record-time")
        assert time_elements.count() == 10
        assert all(text.strip() for text in time_elements.all_inner_texts())

        page.fill("#operand-a", "5")
        page.select_option("#operator", "/")
        page.fill("#operand-b", "0")
        page.wait_for_function(
            "(message) => {"
            "  const banner = document.getElementById('error-banner');"
            "  return banner !== null && !banner.hidden && (banner.textContent || '').includes(message);"
            "}",
            arg=ZERO_DIVISOR_MESSAGE,
            timeout=5_000,
        )
        assert page.is_disabled("#calculate-btn")
        time.sleep(0.5)
        assert len(_record_rows(page)) == 10

    # Der Span-Zaehler ist kumulativ: Erst die Differenz zum Ausgangsstand sagt
    # etwas ueber die Interaktionen aus. Zwischen den beiden Abrufen liegen nur
    # die Browser-Sitzung und ein fester Flush-Wartezeitraum - kein Polling, das
    # selbst Spans erzeugen und den Zaehler treiben wuerde.
    time.sleep(OTEL_FLUSH_SECONDS)
    settled_health = _fetch_health()
    interaction_spans = settled_health["accepted_spans"] - spans_before

    # Traces, Metriken und Logs laufen ueber denselben OTLP-Endpunkt; der
    # Collector muss alle drei Signale angenommen haben (pg_otel liefert SQL-
    # Spans, die Anwendungen Metriken und Logs).
    deadline = time.monotonic() + 60.0
    final_health = settled_health
    while time.monotonic() < deadline:
        final_health = _fetch_health()
        if (
            final_health.get("failed_spans", 1) == 0
            and final_health.get("accepted_metric_points", 0) > 0
            and final_health.get("accepted_log_records", 0) > 0
        ):
            break
        time.sleep(0.5)

    # Jeder Klick exportiert drei Browser-Spans; Nginx, Frontend, Backend,
    # Rechen-Service und pg_otel tragen weitere Server-Spans bei. Die
    # Untergrenze ist damit allein aus echten Interaktionen erreichbar:
    # Scrapes erzeugen seit TASK-36.3 keinen Nginx-Wurzel-Span mehr und liefern
    # hoechstens einen Batch pro 30 s - deutlich weniger als 36 Spans im
    # Messfenster.
    assert interaction_spans >= BROWSER_SPANS_PER_CALCULATION * len(CALCULATIONS), (
        f"Nur {interaction_spans} Spans waehrend der Interaktionen akzeptiert; "
        "das koennten Scrapes allein erklaeren."
    )
    assert final_health["failed_spans"] == 0
    assert final_health["accepted_metric_points"] > 0
    assert final_health["accepted_log_records"] > 0


@pytest.mark.e2e
def test_browser_otlp_spans_are_batched_per_interaction(
    browser_context: BrowserContext,
) -> None:
    """Ein Klick erzeugt genau einen OTLP-POST mit drei Spans derselben Trace-ID."""
    username, password = _seed_credentials()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
        _login(page, username, password)
        # Login und initiales Historienladen exportieren eigene Browser-Spans;
        # erst nach deren Netzwerkruhe zählt der Recorder nur noch die Klick-Interaktion.
        page.wait_for_load_state("networkidle", timeout=15_000)

        exports: list[Request] = []

        def record_export(request: Request) -> None:
            path = request.url.split("?", 1)[0]
            if request.method == "POST" and path.endswith("/otel/v1/traces"):
                exports.append(request)

        page.on("request", record_export)
        exports.clear()
        page.fill("#operand-a", "2")
        page.select_option("#operator", "+")
        page.fill("#operand-b", "3")
        with (
            page.expect_response(
                lambda response: (
                    response.request.method == "POST"
                    and response.url.split("?", 1)[0].endswith("/otel/v1/traces")
                ),
                timeout=15_000,
            ) as response_info,
            page.expect_request(
                lambda request: (
                    request.method == "POST"
                    and request.url.split("?", 1)[0].endswith("/otel/v1/traces")
                ),
                timeout=15_000,
            ) as request_info,
        ):
            page.click("#calculate-btn")
        expect(page.locator("#current-result")).to_have_text("5", timeout=15_000)
        page.wait_for_timeout(500)
        raw_body = request_info.value.post_data
        request_content_type = request_info.value.headers.get("content-type", "")
        response_status = response_info.value.status

    assert raw_body is not None
    assert request_content_type.startswith("application/json")
    assert 200 <= response_status < 300, f"OTLP-Traces-POST antwortete {response_status}"
    body = cast(dict[str, Any], json.loads(raw_body))
    resource_spans = cast(list[dict[str, Any]], body.get("resourceSpans", []))
    spans = [
        span
        for resource_span in resource_spans
        for scope_span in cast(list[dict[str, Any]], resource_span.get("scopeSpans", []))
        for span in cast(list[dict[str, Any]], scope_span.get("spans", []))
    ]

    assert len(exports) == 1, f"Erwartet genau 1 OTLP-POST, beobachtet: {len(exports)}"
    assert sorted(str(span["name"]) for span in spans) == [
        "calculator.calculate",
        "records.load",
        "ui.calculate",
    ]
    assert len({str(span["traceId"]) for span in spans}) == 1


@pytest.mark.e2e
def test_browser_otlp_exports_are_valid_and_acknowledged(
    browser_context: BrowserContext,
) -> None:
    """Traces, Metriken und Logs des Browsers sind gültiges OTLP und werden mit 2xx beantwortet."""
    username, password = _seed_credentials()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
        _login(page, username, password)
        # Login und initiales Historienladen exportieren eigene Signale; erst
        # nach deren Netzwerkruhe stammen alle Exporte aus der Berechnung.
        page.wait_for_load_state("networkidle", timeout=15_000)

        exports = _install_otlp_export_recorder(page)
        exports.clear()
        _submit(page, "2", "+", "3", "5")

        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if {export["signal"] for export in exports} == set(OTLP_SIGNAL_PAYLOAD_KEYS):
                break
            page.wait_for_timeout(100)

    assert exports, "Kein Browser-OTLP-Export beobachtet"
    observed_signals = {export["signal"] for export in exports}
    assert observed_signals == set(OTLP_SIGNAL_PAYLOAD_KEYS), (
        f"Nicht alle OTLP-Signale exportiert: {sorted(observed_signals)}"
    )

    for export in exports:
        signal = export["signal"]
        assert 200 <= export["status"] < 300, (
            f"{signal}: OTLP-POST wurde mit HTTP {export['status']} beantwortet"
        )
        assert export["request_content_type"].startswith("application/json"), (
            f"{signal}: unerwarteter Request-Content-Type {export['request_content_type']!r}"
        )
        body = export["body"]
        assert body, f"{signal}: leerer OTLP-Payload"
        payload = cast(dict[str, Any], json.loads(body))
        assert payload.get(OTLP_SIGNAL_PAYLOAD_KEYS[signal]), (
            f"{signal}: OTLP-Payload ohne {OTLP_SIGNAL_PAYLOAD_KEYS[signal]}"
        )


@pytest.mark.e2e
def test_only_webui_host_port_is_reachable() -> None:
    """Nur der WebUI-Port ist am Host erreichbar; interne Dienstports sind geschlossen."""
    host, webui_port = _base_host_and_port()
    assert _host_port_is_open(host, webui_port), (
        f"WebUI-Port {host}:{webui_port} ist nicht erreichbar; ohne den einzigen "
        "exponierten Port ist der Test nicht aussagekräftig."
    )

    published = _stack_published_host_ports()
    assert published == {webui_port}, (
        f"Der Stack veröffentlicht am Host {sorted(published)}; "
        f"nur {webui_port} darf veröffentlicht sein."
    )


@pytest.mark.e2e
def test_login_with_seed_user_starts_session(browser_context: BrowserContext) -> None:
    """Erfolgreiche Anmeldung öffnet die App und setzt Session- sowie CSRF-Cookie."""
    username, password = _seed_credentials()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
        assert page.is_visible("#login-view")

        _login(page, username, password)

        assert page.is_hidden("#login-view")
        assert page.is_visible("#app-view")
        # ``.session-user`` wird per CSS in Großbuchstaben gerendert; inner_text
        # liefert die Darstellung, geprüft werden Nutzername und Rolle.
        current_user = page.inner_text("#current-user").lower()
        user_name, _, role = current_user.partition(" · ")
        assert user_name == username.lower()
        assert role in {"admin", "user"}

        cookies = {
            name: cookie
            for cookie in page.context.cookies()
            if (name := cookie.get("name")) is not None
        }
        assert {SESSION_COOKIE, CSRF_COOKIE} <= set(cookies)
        assert cookies[SESSION_COOKIE].get("httpOnly") is True
        assert cookies[CSRF_COOKIE].get("httpOnly") is False
        assert cookies[CSRF_COOKIE].get("value") != ""


@pytest.mark.e2e
def test_authenticated_calculation_sends_csrf_and_returns_result(
    browser_context: BrowserContext,
) -> None:
    """Eine Berechnung nach Login trägt den CSRF-Header und zeigt das Ergebnis."""
    username, password = _seed_credentials()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
        _login(page, username, password)
        csrf_value = _cookie_values(page)[CSRF_COOKIE]

        with page.expect_request(
            lambda request: (
                request.method == "POST" and request.url.split("?", 1)[0].endswith("/api/calculate")
            ),
            timeout=15_000,
        ) as request_info:
            _submit(page, "2", "+", "3", "5")

        assert request_info.value.headers.get("x-csrf-token") == csrf_value


@pytest.mark.e2e
def test_logout_ends_session_and_blocks_protected_calls(
    browser_context: BrowserContext,
) -> None:
    """Nach dem Abmelden sind die Cookies weg und geschützte Aufrufe antworten 401."""
    username, password = _seed_credentials()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
        _login(page, username, password)

        _logout(page)

        assert page.is_visible("#login-view")
        assert page.is_hidden("#app-view")
        remaining = _cookie_values(page)
        assert SESSION_COOKIE not in remaining
        assert CSRF_COOKIE not in remaining

        assert _browser_api_status(page, "GET", "/api/history") == 401
        assert _browser_api_status(page, "POST", "/api/calculate") == 401


@pytest.mark.e2e
def test_login_with_invalid_credentials_shows_uniform_error(
    browser_context: BrowserContext,
) -> None:
    """Falsches Passwort und unbekannter Nutzer zeigen dieselbe Meldung ohne Details."""
    username, password = _seed_credentials()
    wrong_password = f"{password}-falsch"
    unknown_user = f"{username}-unbekannt"

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)

        page.fill("#login-username", username)
        page.fill("#login-password", wrong_password)
        page.click("#login-submit")
        expect(page.locator("#login-error")).to_be_visible(timeout=15_000)
        wrong_password_message = page.inner_text("#login-error")

        page.fill("#login-username", unknown_user)
        page.fill("#login-password", f"{wrong_password}-2")
        page.click("#login-submit")
        expect(page.locator("#login-error")).to_have_text(wrong_password_message, timeout=15_000)

        assert page.is_visible("#login-view")
        assert page.is_hidden("#app-view")
        assert LOGIN_FAILED_HINT in wrong_password_message
        assert username not in wrong_password_message
        assert unknown_user not in wrong_password_message
        assert wrong_password not in wrong_password_message


@pytest.mark.e2e
def test_missing_session_redirects_to_login(browser_context: BrowserContext) -> None:
    """Ohne Session-Cookie zeigt die SPA die Anmeldung und /api/session antwortet 401."""
    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)

        page.wait_for_selector("#login-view:not([hidden])", timeout=15_000)
        assert page.is_visible("#login-view")
        assert page.is_hidden("#app-view")
        assert _browser_api_status(page, "GET", "/api/session") == 401


@pytest.mark.e2e
def test_invalidated_session_redirects_to_login(browser_context: BrowserContext) -> None:
    """Ein verworfenes Session-Cookie führt beim Neuladen zurück zur Anmeldung."""
    username, password = _seed_credentials()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with _browser_page(browser_context) as page:
        page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
        _login(page, username, password)

        page.context.clear_cookies()
        page.reload(wait_until="networkidle", timeout=30_000)

        page.wait_for_selector("#login-view:not([hidden])", timeout=15_000)
        assert page.is_visible("#login-view")
        assert page.is_hidden("#app-view")
        assert _browser_api_status(page, "GET", "/api/history") == 401
