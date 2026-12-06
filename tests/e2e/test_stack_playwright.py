#!/usr/bin/env python3
# Linting: ruff check tests/e2e/test_stack_playwright.py
# Testing: CALC_RUN_E2E=1 pytest tests/e2e/test_stack_playwright.py
# Frameworks: ruff, pytest, playwright
"""Playwright-E2E-Test gegen den einzigen exponierten Loopback-Port.

Der Test wird nur mit ``CALC_RUN_E2E=1`` ausgeführt und erwartet einen
vollständig laufenden Stack unter ``http://localhost:<WEBUI_PORT>``. Chromium
startet headless mit ``/usr/bin/chromium-browser``; Profil und temporäre
Artefakte liegen ausschließlich unter ``<main-repo-root>/tmp/ce2e`` bzw.
``<main-repo-root>/tmp``.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, cast
from urllib.request import urlopen

import pytest
from playwright.sync_api import Page, sync_playwright

GIT_ROOT = Path(__file__).resolve().parents[2]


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
            page.goto(BASE_URL, wait_until="networkidle", timeout=30_000)

            top_box = page.locator("#top-calculator-pane").bounding_box()
            bottom_box = page.locator("#bottom-records-pane").bounding_box()
            assert top_box is not None
            assert bottom_box is not None
            assert bottom_box["y"] >= top_box["y"] + top_box["height"] - 1

            for operand_a, operator, operand_b, result in CALCULATIONS:
                _submit(page, operand_a, operator, operand_b, result)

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

    deadline = time.monotonic() + 10.0
    metrics = _fetch_health()
    while time.monotonic() < deadline:
        metrics = _fetch_health()
        if metrics.get("accepted_spans", 0) > 0 and metrics.get("failed_spans", 1) == 0:
            break
        time.sleep(0.5)

    assert metrics["accepted_spans"] > 0
    assert metrics["failed_spans"] == 0
