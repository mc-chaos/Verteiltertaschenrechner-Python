#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_webui_flows.py
# Testing: pytest tests/unit/test_webui_flows.py
# Frameworks: ruff, pytest

"""Regressionstests für Browser-Telemetrie und UI-Flows (TASK-62, F1/F2, RED).

Die Doku-Prüfung fand funktionale Lücken, die die reinen Token-Tests nicht
abdecken: app.js ruft die OTel-Helfer nie auf, Metrik-Datenpunkte sind leer,
Logs ohne Trace-Korrelation; Session/Login laden weder Verlauf noch
Admin-Liste, Admin-Zeilen haben keine Aktionen, die Null-Divisor-Prüfung
reagiert nicht auf Eingabe. Geprüft wird der Aufruf-/Listener-Pfad, nicht nur
die Definition. Funktionsnamen stammen aus der bestehenden Datei; wer sie
umbenennt, muss die Verhaltensmerkmale (Aufrufe, Aktionen, Meldungen) erhalten.
"""

from __future__ import annotations

import re
from typing import Final

import pytest

from tests.unit.webui_contract_helpers import (
    block_rumpf,
    funktions_rumpf,
    lies_webui_datei,
)

APP_PFAD: Final[str] = "services/webui/static/app.js"
OTEL_PFAD: Final[str] = "services/webui/static/otel-browser.js"
OTEL_HELFER: Final[tuple[str, ...]] = (
    "tracedFetch",
    "exportiereTraces",
    "exportiereMetrik",
    "exportiereLogs",
)
NULL_MELDUNG: Final[str] = "Null ist als Divisor nicht erlaubt."


@pytest.mark.parametrize("helfer", OTEL_HELFER)
def test_app_js_ruft_otel_helfer_auf(helfer: str) -> None:
    """F1: app.js ruft jeden OTel-Helfer auf; Exporte bleiben fehlertolerant."""
    app = lies_webui_datei(APP_PFAD)
    assert re.search(rf"\b{helfer}\s*\(", app), f"{helfer} wird in app.js nie aufgerufen."
    if helfer.startswith("exportiere"):
        otel = lies_webui_datei(OTEL_PFAD)
        assert ".catch(" in funktions_rumpf(otel, helfer), f"{helfer} fängt Fehler nicht ab."


def test_otel_metrik_hat_datenpunkte() -> None:
    """F1: exportiereMetrik sendet echte Datenpunkte (Wert plus Zeitstempel)."""
    rumpf = funktions_rumpf(lies_webui_datei(OTEL_PFAD), "exportiereMetrik")
    assert not re.search(r"dataPoints:\s*\[\s*\]", rumpf), "dataPoints ist leer."
    assert re.search(r"asDouble|\bsum\b|\bcount\b", rumpf), "Kein Messwert im Datenpunkt."
    assert "timeUnixNano" in rumpf, "Datenpunkt ohne Zeitstempel."


def test_otel_logs_mit_trace_korrelation() -> None:
    """F1: Log-Records tragen traceId und spanId der Interaktion."""
    rumpf = funktions_rumpf(lies_webui_datei(OTEL_PFAD), "exportiereLogs")
    assert "traceId" in rumpf and "spanId" in rumpf, "Log ohne Trace-Korrelation."


def test_session_erfolg_laedt_verlauf_und_admin() -> None:
    """F2: Der Erfolgs-/Anzeigepfad von Session/Login lädt Verlauf und Admin-Liste."""
    app = lies_webui_datei(APP_PFAD)
    pfad = "".join(funktions_rumpf(app, name) for name in ("zeigeApp", "ladeSession", "sendeLogin"))
    assert "ladeVerlauf(" in pfad, "Verlauf wird nach Session/Login nicht geladen."
    assert "ladeAdminNutzer(" in pfad, "Admin-Liste wird nach Session/Login nicht geladen."
    assert "admin" in pfad, "Admin-Liste ohne Rollenprüfung."


def test_admin_zeilen_haben_aktionen() -> None:
    """F2: Admin-Zeilen bieten Rollen-/Status- und Lösch-Aktionen mit Bindung."""
    rumpf = funktions_rumpf(lies_webui_datei(APP_PFAD), "ladeAdminNutzer")
    assert "ladeAdminNutzerUmschalten" in rumpf, "PATCH-Aktion nicht an Zeile gebunden."
    assert "loescheAdminNutzer" in rumpf, "DELETE-Aktion nicht an Zeile gebunden."
    assert re.search(
        r"createElement\(\s*[\"'](button|select)[\"']|addEventListener|onclick", rumpf
    ), "Keine Buttons/Selects bzw. Listener in den Admin-Zeilen."


def _validierungs_handler(app: str, feld_id: str) -> str:
    """Liefert den Text des input/change-Handlers eines Feldes (benannt oder inline)."""
    muster = (
        rf"getElementById\(\s*[\"']{feld_id}[\"']\s*\)\s*"
        rf"\.addEventListener\(\s*[\"'](?:input|change)[\"']\s*,\s*"
    )
    treffer = re.search(muster, app)
    if treffer is None:
        pytest.fail(f"input/change-Listener auf #{feld_id} fehlt.")
    rest = app[treffer.end() :]
    name = re.match(r"[A-Za-z_$][\w$]*", rest)
    if name:
        return funktions_rumpf(app, name.group(0))
    klammer = rest.find("{")
    if klammer != -1:
        return block_rumpf(rest, klammer)
    pytest.fail(f"Handler von #{feld_id} nicht auflösbar (benannter Handler erwartet).")


@pytest.mark.parametrize("feld_id", ["operand-b", "operator"])
def test_validierung_reagiert_auf_eingabe(feld_id: str) -> None:
    """Zusatz: Eingabe/Operatorwechsel prüft sofort, deaktiviert den Button und meldet."""
    handler = _validierungs_handler(lies_webui_datei(APP_PFAD), feld_id)
    assert "calculate-btn" in handler, "Handler adressiert den Rechen-Button nicht."
    assert "disabled" in handler, "Handler deaktiviert den Button nicht."
    assert NULL_MELDUNG in handler, "Handler zeigt die Null-Divisor-Meldung nicht."
