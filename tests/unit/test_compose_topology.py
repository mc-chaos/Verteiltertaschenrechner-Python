#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_compose_topology.py
# Testing: pytest tests/unit/test_compose_topology.py
# Frameworks: ruff, pytest
"""Unit-Tests für die Topologie der Compose-Datei.

ADR-006 verlangt unabhängige Rechendienste (calcops). Ein kranker calcops
darf den Stack-Start nicht blockieren, deshalb darf ``backend`` nicht per
``service_healthy`` auf calcops warten. Die Datei wird nur geparst; es wird
kein Podman, Netzwerk oder laufender Dienst benötigt.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest
import yaml

_COMPOSE = Path(__file__).resolve().parents[2] / "podman-compose.yml"
_CALCOPS = ("calc-add", "calc-sub", "calc-mul", "calc-div")


def _services() -> dict[str, Any]:
    """Lädt die Service-Definitionen aus ``podman-compose.yml``."""
    with _COMPOSE.open(encoding="utf-8") as handle:
        data = cast("dict[str, Any]", yaml.safe_load(handle))
    assert isinstance(data, dict), "podman-compose.yml muss ein Mapping sein"
    services = data.get("services")
    assert isinstance(services, dict), "podman-compose.yml braucht services"
    return cast("dict[str, Any]", services)


def _depends_on(service: str) -> dict[str, Any]:
    """Liefert die ``depends_on``-Einträge eines Service als Mapping."""
    entry = cast("dict[str, Any]", _services()[service])
    dependencies = entry.get("depends_on", {})
    if isinstance(dependencies, list):
        names = cast("list[object]", dependencies)
        return {str(name): {} for name in names}
    assert isinstance(dependencies, dict), "depends_on muss Mapping oder Liste sein"
    return cast("dict[str, Any]", dependencies)


def _condition(dependencies: dict[str, Any], name: str) -> str | None:
    """Liefert die Bedingung eines Abhängigkeits-Eintrags, falls vorhanden."""
    entry = dependencies.get(name)
    if not isinstance(entry, dict):
        return None
    condition = cast("dict[str, Any]", entry).get("condition")
    return condition if isinstance(condition, str) else None


@pytest.mark.parametrize("calcops", _CALCOPS)
def test_backend_does_not_wait_for_calcops_health(calcops: str) -> None:
    """``backend`` darf calcops nicht per ``service_healthy`` blockieren."""
    dependencies = _depends_on("backend")
    assert _condition(dependencies, calcops) != "service_healthy", (
        f"backend wartet per service_healthy auf {calcops}; "
        "ADR-006 verlangt unabhängige Rechendienste"
    )
