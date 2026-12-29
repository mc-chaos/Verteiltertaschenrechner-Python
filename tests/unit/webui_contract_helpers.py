#!/usr/bin/env python3
# Linting: ruff check tests/unit/webui_contract_helpers.py
# Testing: pytest tests/unit/test_webui_assets.py tests/unit/test_webui_scripts.py tests/unit/test_webui_nginx_config.py
# Frameworks: ruff, pytest

"""Gemeinsame Helfer der TASK-62-WebUI-Vertragstests (RED vor Implementierung).

Die Produktdateien (``services/webui/static/*``, ``services/webui/nginx.conf``)
existieren noch nicht; ``lies_webui_datei`` lässt jeden Test deshalb explizit
fehlschlagen statt still zu bestehen (keine vakuösen Negativ-Assertions).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

import pytest

GIT_WURZEL: Final[Path] = Path(__file__).resolve().parents[2]


def lies_webui_datei(relativ: str) -> str:
    """Liest eine TASK-62-Produktdatei; fehlt sie, scheitert der Test explizit.

    Args:
        relativ: Pfad relativ zur Git-Wurzel, z. B. ``services/webui/nginx.conf``.

    Returns:
        Den Dateiinhalt als Text.
    """
    pfad = GIT_WURZEL / relativ
    if not pfad.is_file():
        pytest.fail(f"Produktdatei fehlt: {relativ} (TASK-62 noch nicht implementiert)")
    return pfad.read_text(encoding="utf-8")


def fehlende_token(text: str, vorgaben: tuple[str, ...]) -> list[str]:
    """Liefert die Vertrags-Token, die im Text fehlen.

    Args:
        text: Der zu prüfende Dateiinhalt.
        vorgaben: Die geforderten wörtlichen Bestandteile.

    Returns:
        Die fehlenden Token in der Reihenfolge der Vorgabe.
    """
    return [wort for wort in vorgaben if wort not in text]


def oeffnender_tag(html: str, element_id: str) -> str:
    """Liefert den öffnenden Tag des Elements mit der gegebenen ID.

    Args:
        html: Der HTML-Quelltext.
        element_id: Die gesuchte Element-ID (ohne ``#``).

    Returns:
        Den öffnenden Tag als Text; fehlt das Element, scheitert der Test.
    """
    muster = r"<[a-zA-Z][^>]*\bid=\"" + re.escape(element_id) + r'"[^>]*>'
    treffer = re.search(muster, html)
    if treffer is None:
        pytest.fail(f"HTML-Element mit id '{element_id}' fehlt.")
    return treffer.group(0)


def block_rumpf(text: str, klammer_pos: int) -> str:
    """Schneidet den Rumpf eines geschweiften Blocks ab der öffnenden Klammer aus.

    Args:
        text: Der Gesamttext (z. B. nginx.conf).
        klammer_pos: Index der öffnenden geschweiften Klammer.

    Returns:
        Den Blockrumpf ohne die äußeren Klammern (verschachtelte Blöcke inklusive).
    """
    tiefe = 0
    for index in range(klammer_pos, len(text)):
        if text[index] == "{":
            tiefe += 1
        elif text[index] == "}":
            tiefe -= 1
            if tiefe == 0:
                return text[klammer_pos + 1 : index]
    pytest.fail("Block ohne schließende Klammer gefunden.")


def funktions_rumpf(js: str, name: str) -> str:
    """Liefert den Rumpf einer benannten JS-Funktion (auch async).

    Args:
        js: Der JavaScript-Quelltext.
        name: Der Funktionsname aus der bestehenden Datei.

    Returns:
        Den Funktionsrumpf ohne die äußeren Klammern; fehlt die Funktion,
        scheitert der Test explizit.
    """
    muster = rf"function\s+{re.escape(name)}\s*\([^)]*\)\s*"
    treffer = re.search(muster, js)
    if treffer is None:
        pytest.fail(f"Funktion '{name}' fehlt im Skript.")
    klammer = js.find("{", treffer.end())
    if klammer == -1:
        pytest.fail(f"Funktion '{name}' ohne Rumpf gefunden.")
    return block_rumpf(js, klammer)


def finde_bloecke(text: str, kopf_muster: str) -> list[tuple[str, str]]:
    """Liefert (Kopf, Rumpf) aller Blöcke, deren Kopf auf das Muster passt.

    Args:
        text: Der Gesamttext (z. B. nginx.conf).
        kopf_muster: Regex für den Kopf ohne die öffnende Klammer.

    Returns:
        Die Blöcke in Fundreihenfolge; der Kopf ist ohne Klammer und getrimmt.
    """
    bloecke: list[tuple[str, str]] = []
    for treffer in re.finditer(kopf_muster + r"\{", text):
        kopf = treffer.group(0)[:-1].strip()
        bloecke.append((kopf, block_rumpf(text, treffer.end() - 1)))
    return bloecke
