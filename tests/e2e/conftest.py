#!/usr/bin/env python3
# Linting: ruff check tests/e2e/conftest.py
# Testing: CALC_RUN_E2E=1 pytest tests/e2e
# Frameworks: ruff, pytest
"""Pytest-Konfiguration für die Playwright-E2E-Suite.

Ohne ``CALC_RUN_E2E=1`` werden alle E2E-Tests übersprungen, damit die schnelle
Unit-/Integrations-Suite offline ohne laufenden Podman-Stack grün bleibt.
"""

import os

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Markiert alle E2E-Tests als Skip, wenn kein laufender Stack erwartet wird."""
    if os.environ.get("CALC_RUN_E2E") == "1":
        return
    skip_marker = pytest.mark.skip(
        reason="E2E deaktiviert; mit CALC_RUN_E2E=1 und laufendem Stack ausführen."
    )
    for item in items:
        if "e2e" in item.keywords:
            item.add_marker(skip_marker)
