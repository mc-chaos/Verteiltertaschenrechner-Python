#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_webui_port.py
# Testing: pytest tests/unit/test_webui_port.py
# Frameworks: ruff, pytest
"""Statische Vertragstests für den einheitlichen WebUI-Port 8110.

Die WebUI veröffentlicht am Host standardmäßig Port 8110; intern bleibt Nginx
auf 8080. Die Dateien werden nur gelesen, kein Podman oder Netzwerk benötigt.
"""

import re
from pathlib import Path
from typing import Any, cast

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def read_project_file(relative_path: str) -> str:
    """Liest eine versionierte Projektdatei als UTF-8-Text.

    Args:
        relative_path: Pfad der Datei relativ zur Projektwurzel.

    Returns:
        Vollständiger Textinhalt der Datei.
    """
    return (PROJECT_ROOT / relative_path).read_text(encoding="utf-8")


def test_compose_maps_webui_onto_host_port_8110_by_default() -> None:
    """Prüft das Host-Mapping: Default 8110, intern weiterhin 8080."""
    compose = read_project_file("podman-compose.yml")

    assert "${LOOPBACK_BIND:-127.0.0.1}:${WEBUI_PORT:-8110}:8080" in compose, (
        "webui muss standardmäßig auf Host-Port 8110 veröffentlichen; "
        "der interne Nginx-Port bleibt 8080"
    )


def test_compose_mounts_webui_tls_directory_read_only() -> None:
    """Prüft, dass webui das TLS-Verzeichnis schreibgeschützt einbindet."""
    compose = cast("dict[str, Any]", yaml.safe_load(read_project_file("podman-compose.yml")))
    webui = cast("dict[str, Any]", compose["services"]["webui"])
    volumes = cast("list[object]", webui.get("volumes", []))

    assert any(
        isinstance(volume, str) and "WEBUI_TLS_DIR" in volume and ":/etc/nginx/tls:ro" in volume
        for volume in volumes
    ), f"webui bindet kein TLS-Verzeichnis read-only ein: {volumes!r}"


def test_e2e_base_url_defaults_to_https() -> None:
    """Prüft, dass die E2E-Suite ohne Override auf HTTPS zielt."""
    e2e = read_project_file("tests/e2e/test_stack_playwright.py")
    default = re.search(
        r'environ\.get\(\s*"CALC_E2E_BASE_URL",\s*f"([^"]+)"',
        e2e,
    )

    assert default is not None, "E2E-Basis-URL lässt sich nicht aus der Umgebung auflösen"
    assert default.group(1).startswith("https://localhost:"), (
        f"E2E-Basis-URL ist nicht HTTPS: {default.group(1)!r}"
    )


def test_e2e_browser_context_ignores_self_signed_https_errors() -> None:
    """Prüft, dass Playwright das selbstsignierte WebUI-Zertifikat akzeptiert."""
    e2e = read_project_file("tests/e2e/test_stack_playwright.py")
    launch = re.search(r"launch_persistent_context\((.*?)\n\s*\)", e2e, re.DOTALL)

    assert launch is not None, "launch_persistent_context-Aufruf nicht gefunden"
    assert "ignore_https_errors=True" in launch.group(1), (
        "Playwright-Kontext muss ignore_https_errors=True setzen"
    )


def test_stack_down_falls_back_to_webui_port_8110() -> None:
    """Prüft den WEBUI_PORT-Fallback des Abbaus ohne lokale Konfiguration."""
    script = read_project_file("scripts/stack-down.sh")

    fallback = re.search(r'export WEBUI_PORT="([^"]*)"', script)
    assert fallback is not None, "stack-down.sh exportiert keinen WEBUI_PORT-Fallback"
    assert fallback.group(1) == "8110", (
        f"stack-down.sh fällt auf WEBUI_PORT={fallback.group(1)} zurück statt auf 8110"
    )
