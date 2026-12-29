#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_webui_assets.py
# Testing: pytest tests/unit/test_webui_assets.py
# Frameworks: ruff, pytest

"""Vertragstests für WebUI-HTML und -CSS (TASK-62, RED vor Implementierung).

Statische Text-/Regex-Assertions auf ``services/webui/static/index.html`` und
``styles.css``: Pflicht-IDs, Operator-Optionen, horizontale Zweiteilung,
initiale Sichtbarkeit, Labels/Formulare/ARIA, OTel-Meta und Asset-Referenzen.
Kein Node/Browser; fehlende Produktdateien lassen jeden Test explizit scheitern.
"""

from __future__ import annotations

import re
from typing import Final

import pytest

from tests.unit.webui_contract_helpers import (
    fehlende_token,
    lies_webui_datei,
    oeffnender_tag,
)

HTML_PFAD: Final[str] = "services/webui/static/index.html"
CSS_PFAD: Final[str] = "services/webui/static/styles.css"
PFLICHT_IDS: Final[tuple[str, ...]] = (
    "top-calculator-pane",
    "bottom-records-pane",
    "operand-a",
    "operator",
    "operand-b",
    "calculate-btn",
    "current-result",
    "error-banner",
    "records-body",
    "records-empty",
    "calculator-form",
    "login-view",
    "login-form",
    "login-username",
    "login-password",
    "login-submit",
    "login-error",
    "app-view",
    "current-user",
    "logout-btn",
    "admin-view",
    "admin-user-list",
    "admin-user-form",
    "admin-username",
    "admin-password",
    "admin-role",
    "admin-submit",
    "admin-error",
    "project-name",
)
LABEL_PFLICHT_IDS: Final[tuple[str, ...]] = (
    "operand-a",
    "operator",
    "operand-b",
    "login-username",
    "login-password",
    "admin-username",
    "admin-password",
    "admin-role",
)


def test_html_pflicht_ids_vorhanden() -> None:
    """Alle Pflicht-IDs der Rechner-, Login-, App- und Admin-Ansicht existieren."""
    html = lies_webui_datei(HTML_PFAD)
    fehlend = [element_id for element_id in PFLICHT_IDS if f'id="{element_id}"' not in html]
    assert not fehlend, f"Fehlende Pflicht-IDs: {fehlend}"


def test_html_operator_optionen_exakt() -> None:
    """Das Operator-Select bietet exakt die Optionen +, -, *, / in dieser Reihenfolge."""
    html = lies_webui_datei(HTML_PFAD)
    tag = oeffnender_tag(html, "operator")
    assert tag.startswith("<select"), "operator muss ein <select> sein."
    start = html.find(tag)
    ende = html.find("</select>", start)
    assert ende != -1, "operator-Select ohne schließenden Tag."
    werte = re.findall(r'<option[^>]*\bvalue="([^"]*)"', html[start:ende])
    assert werte == ["+", "-", "*", "/"]


def test_html_zweiteilung_reihenfolge() -> None:
    """Der Historien-Bereich steht strukturell nach dem Rechner-Bereich."""
    html = lies_webui_datei(HTML_PFAD)
    oben = html.find('id="top-calculator-pane"')
    unten = html.find('id="bottom-records-pane"')
    assert oben != -1 and unten != -1
    assert oben < unten, "bottom-records-pane muss nach top-calculator-pane folgen."


def test_html_sichtbarkeit_initial() -> None:
    """Login ist initial sichtbar; app-view und admin-view starten mit hidden."""
    html = lies_webui_datei(HTML_PFAD)
    assert re.search(r"\bhidden\b", oeffnender_tag(html, "app-view"))
    assert re.search(r"\bhidden\b", oeffnender_tag(html, "admin-view"))
    assert not re.search(r"\bhidden\b", oeffnender_tag(html, "login-view"))


@pytest.mark.parametrize("formular_id", ["calculator-form", "login-form", "admin-user-form"])
def test_html_formulare_novalidate(formular_id: str) -> None:
    """Die Formulare tragen novalidate; die Validierung übernimmt app.js."""
    html = lies_webui_datei(HTML_PFAD)
    assert "novalidate" in oeffnender_tag(html, formular_id)


@pytest.mark.parametrize("feld_id", ["login-password", "admin-password"])
def test_html_passwortfelder_typ_password(feld_id: str) -> None:
    """Passwortfelder sind type=password."""
    html = lies_webui_datei(HTML_PFAD)
    assert 'type="password"' in oeffnender_tag(html, feld_id)


@pytest.mark.parametrize("bereich_id", ["error-banner", "login-error"])
def test_html_aria_live_fehlerbereiche(bereich_id: str) -> None:
    """Fehlerbereiche kündigen Änderungen per aria-live an."""
    html = lies_webui_datei(HTML_PFAD)
    assert "aria-live" in oeffnender_tag(html, bereich_id)


def test_html_labels_for_verknuepft() -> None:
    """Jedes Eingabefeld hat ein per for verknüpftes Label."""
    html = lies_webui_datei(HTML_PFAD)
    fehlend = [feld for feld in LABEL_PFLICHT_IDS if f'for="{feld}"' not in html]
    assert not fehlend, f"Labels ohne for-Verknüpfung: {fehlend}"


def test_html_traceparent_meta_vorhanden() -> None:
    """Das leere OTel-Meta steht wortgleich für den Nginx-sub_filter bereit."""
    html = lies_webui_datei(HTML_PFAD)
    assert '<meta name="otel-traceparent" content="">' in html


def test_html_asset_referenzen() -> None:
    """HTML lädt styles.css, app.js und otel-browser.js lokal (mit/ohne /static/)."""
    html = lies_webui_datei(HTML_PFAD)
    assert re.search(r'href="(/static/)?styles\.css"', html), "styles.css nicht verlinkt."
    assert re.search(r'src="(/static/)?app\.js"', html), "app.js nicht eingebunden."
    assert re.search(r'src="(/static/)?otel-browser\.js"', html), "otel-browser.js fehlt."


def test_html_project_name_python() -> None:
    """Das Projektname-Element trägt den Text Python."""
    html = lies_webui_datei(HTML_PFAD)
    assert re.search(r'id="project-name"[^>]*>[^<]*Python', html)


def test_html_records_body_als_liste() -> None:
    """Die Historie ist eine geordnete Liste (ol#records-body)."""
    html = lies_webui_datei(HTML_PFAD)
    assert re.search(r'<ol[^>]*\bid="records-body"', html)


def test_css_panes_getrennt() -> None:
    """CSS adressiert beide Panes und trennt sie sichtbar (border/flex/grid)."""
    css = lies_webui_datei(CSS_PFAD)
    fehlend = fehlende_token(css, ("#top-calculator-pane", "#bottom-records-pane"))
    assert not fehlend, f"CSS-Selektoren fehlen: {fehlend}"
    assert re.search(r"\b(border|flex|grid)\b", css), "Keine sichtbare Trennung erkennbar."


def test_css_focus_visible() -> None:
    """Tastatur-Fokus ist über :focus-visible sichtbar gestaltet."""
    css = lies_webui_datei(CSS_PFAD)
    assert ":focus-visible" in css


def test_css_hidden_regel() -> None:
    """[hidden] blendet Elemente unabhängig von Pane-Display-Regeln aus."""
    css = lies_webui_datei(CSS_PFAD)
    regel = re.search(r"\[hidden\][^{]*\{([^}]*)\}", css)
    assert regel is not None, "[hidden]-Regel fehlt."
    assert re.search(r"display:\s*none", regel.group(1))


def test_css_keine_externen_quellen() -> None:
    """Keine externen URLs/CDNs oder @import (CSP default-src 'self')."""
    css = lies_webui_datei(CSS_PFAD)
    assert not re.search(r"https?://", css), "Externe URL im CSS."
    assert "@import" not in css
