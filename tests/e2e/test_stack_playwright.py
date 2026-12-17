#!/usr/bin/env python3
# Linting: ruff check tests/e2e/test_stack_playwright.py
# Testing: CALC_RUN_E2E=1 pytest tests/e2e/test_stack_playwright.py
# Frameworks: ruff, pytest, playwright
"""Playwright-E2E-Test gegen den einzigen exponierten Loopback-Port.

Der Test wird nur mit ``CALC_RUN_E2E=1`` ausgeführt und erwartet einen
vollständig laufenden Stack unter ``http://localhost:<WEBUI_PORT>``. Vor jeder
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
import subprocess
import time
from pathlib import Path
from typing import Any, cast
from urllib.request import urlopen

import pytest
from playwright.sync_api import Page, Request, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

GIT_ROOT = Path(__file__).resolve().parents[2]
TRACEPARENT_PATTERN = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-01")
E2E_USERNAME = os.environ.get("CALC_E2E_USERNAME", "user1")
E2E_PASSWORD_ENV = "SEED_USER1_PASSWORD"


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
BASE_URL = os.environ.get(
    "CALC_E2E_BASE_URL",
    f"http://localhost:{os.environ.get('WEBUI_PORT', '8080')}",
)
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


def _fetch_health() -> dict[str, Any]:
    """Liest ``/api/health`` über den einzigen exponierten Loopback-Port."""
    with urlopen(f"{BASE_URL}/api/health", timeout=5) as response:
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


def _login(page: Page) -> None:
    """Meldet sich über das SPA-Formular an und wartet auf die Rechenansicht.

    Benutzername und Passwort stammen aus der Umgebung des laufenden Stacks
    (``CALC_E2E_USERNAME``, Default ``user1``; ``SEED_USER1_PASSWORD``). Die
    Werte werden nie ausgegeben, auch nicht in Fehlermeldungen.
    """
    password = os.environ.get(E2E_PASSWORD_ENV)
    if not password:
        pytest.fail(
            f"{E2E_PASSWORD_ENV} ist nicht gesetzt; ohne Startnutzer-Passwort "
            "kann sich die E2E-Suite nicht anmelden."
        )

    page.locator("#login-view").wait_for(state="visible", timeout=15_000)
    page.fill("#login-username", E2E_USERNAME)
    page.fill("#login-password", password)
    try:
        # Die Historie wird direkt nach erfolgreichem Login geladen; ihre
        # Antwort macht den Login-Erfolg deterministisch beobachtbar.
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


def _submit(page: Page, operand_a: str, operator: str, operand_b: str, result: str) -> None:
    """Füllt das Formular aus, sendet es und wartet auf das Ergebnis."""
    page.fill("#operand-a", operand_a)
    page.select_option("#operator", operator)
    page.fill("#operand-b", operand_b)
    page.click("#calculate-btn")
    page.wait_for_function(
        "(expected) => document.getElementById('current-result').textContent.trim() === expected",
        arg=result,
        timeout=15_000,
    )
    expression = f"{operand_a} {operator} {operand_b}"
    page.wait_for_function(
        """([expression, result]) => {
            const row = document.querySelector('#records-body li.record-row');
            if (!row) { return false; }
            const text = row.textContent || '';
            return text.includes(expression) && text.includes(`= ${result}`);
        }""",
        arg=[expression, result],
        timeout=15_000,
    )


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


@pytest.mark.e2e
def test_full_stack_ui_geometry_calculations_and_observability() -> None:
    """Prüft Health, Geometrie, Berechnungen, Nullschutz und Telemetrie im Browser."""
    _prepare_temporary_directories()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"
    assert health["collector_healthy"] is True

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(CHROMIUM_PROFILE),
            executable_path="/usr/bin/chromium-browser",
            headless=True,
            viewport={"width": 1280, "height": 900},
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-crash-reporter"],
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            requests = _install_request_recorder(page)
            page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
            _login(page)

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

            page.wait_for_function(
                "() => document.querySelectorAll('#records-body li.record-row').length === 10",
                timeout=15_000,
            )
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
        finally:
            context.close()

    # Traces, Metriken und Logs laufen ueber denselben OTLP-Endpunkt; der
    # Collector muss alle drei Signale angenommen haben (pg_otel liefert SQL-
    # Spans, die Anwendungen Metriken und Logs).
    deadline = time.monotonic() + 60.0
    final_health = _fetch_health()
    while time.monotonic() < deadline:
        final_health = _fetch_health()
        if (
            final_health.get("accepted_spans", 0) > 0
            and final_health.get("failed_spans", 1) == 0
            and final_health.get("accepted_metric_points", 0) > 0
            and final_health.get("accepted_log_records", 0) > 0
        ):
            break
        time.sleep(0.5)

    assert final_health["accepted_spans"] > 0
    assert final_health["failed_spans"] == 0
    assert final_health["accepted_metric_points"] > 0
    assert final_health["accepted_log_records"] > 0


@pytest.mark.e2e
def test_browser_otlp_spans_are_batched_per_interaction() -> None:
    """Ein Klick erzeugt genau einen OTLP-POST mit drei Spans derselben Trace-ID."""
    _prepare_temporary_directories()

    health = _wait_for_healthy_stack()
    assert health["status"] == "ok"

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(CHROMIUM_PROFILE),
            executable_path="/usr/bin/chromium-browser",
            headless=True,
            viewport={"width": 1280, "height": 900},
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-crash-reporter"],
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)
            _login(page)
            # Login und initiales Historienladen exportieren eigene Browser-Spans;
            # erst nach deren Netzwerkruhe zählt der Recorder nur noch die Klick-Interaktion.
            page.wait_for_load_state("networkidle", timeout=15_000)

            exports: list[Request] = []

            def record_export(request: Request) -> None:
                path = request.url.split("?", 1)[0]
                if request.method == "POST" and path.endswith("/otel/v1/traces"):
                    exports.append(request)

            page.on("request", record_export)
            page.fill("#operand-a", "2")
            page.select_option("#operator", "+")
            page.fill("#operand-b", "3")
            with page.expect_request(
                lambda request: (
                    request.method == "POST"
                    and request.url.split("?", 1)[0].endswith("/otel/v1/traces")
                ),
                timeout=15_000,
            ) as request_info:
                page.click("#calculate-btn")
            page.wait_for_function(
                "() => document.getElementById('current-result').textContent.trim() === '5'",
                timeout=15_000,
            )
            page.wait_for_timeout(500)
            raw_body = request_info.value.post_data
        finally:
            context.close()

    assert raw_body is not None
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
