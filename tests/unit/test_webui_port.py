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


def test_stack_down_falls_back_to_webui_port_8110() -> None:
    """Prüft den WEBUI_PORT-Fallback des Abbaus ohne lokale Konfiguration."""
    script = read_project_file("scripts/stack-down.sh")

    fallback = re.search(r'export WEBUI_PORT="([^"]*)"', script)
    assert fallback is not None, "stack-down.sh exportiert keinen WEBUI_PORT-Fallback"
    assert fallback.group(1) == "8110", (
        f"stack-down.sh fällt auf WEBUI_PORT={fallback.group(1)} zurück statt auf 8110"
    )
