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

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Final, cast

import pytest

from tests.unit.webui_contract_helpers import (
    GIT_WURZEL,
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


# --- Laufzeit-Regression F1 (Validator): Fehlerbanner darf nicht verschwinden ---
# Node führt die echten Produktdateien mit minimalem DOM-/Fetch-Stub aus; der
# Treiber löst eine 503-Antwort mit Retry-After aus und dispatcht die Listener.

DOM_STUB: Final[str] = """
function makeElement(id) {
  return {
    id, textContent: "", hidden: false, value: "", disabled: false,
    className: "", dateTime: "", children: [], attributes: {}, listeners: {},
    setAttribute(k, v) { this.attributes[k] = String(v); },
    removeAttribute(k) { delete this.attributes[k]; },
    getAttribute(k) { return this.attributes[k] ?? null; },
    addEventListener(typ, fn) { (this.listeners[typ] ||= []).push(fn); },
    appendChild(kind) { this.children.push(kind); return kind; },
    append(...kinder) { this.children.push(...kinder); },
    replaceChildren(...kinder) { this.children = [...kinder]; },
  };
}
const elemente = new Map();
function holElement(id) {
  if (!elemente.has(id)) elemente.set(id, makeElement(id));
  return elemente.get(id);
}
globalThis.document = {
  cookie: "",
  getElementById: holElement,
  createElement: (tag) => makeElement(tag),
  querySelector: () => null,
};
if (!globalThis.crypto || !globalThis.crypto.getRandomValues) {
  globalThis.crypto = {
    getRandomValues(bytes) {
      for (let i = 0; i < bytes.length; i++) bytes[i] = (i * 37 + 11) % 256;
      return bytes;
    },
  };
}
globalThis.__calc = { status: 200, body: { result: "16.5" }, headers: {} };
function stubAntwort(status, body, headers) {
  const kopf = headers || {};
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (name) => kopf[String(name).toLowerCase()] ?? null },
    json: async () => body,
  };
}
globalThis.fetch = async (url) => {
  const pfad = String(url);
  if (pfad === "/api/session") return stubAntwort(200, { user: { name: "probe", role: "user" } });
  if (pfad === "/api/history") return stubAntwort(200, { items: [] });
  if (pfad === "/api/calculate") {
    return stubAntwort(globalThis.__calc.status, globalThis.__calc.body, globalThis.__calc.headers);
  }
  if (pfad.startsWith("/otel/")) return stubAntwort(200, {});
  return stubAntwort(404, {});
};
"""

TREIBER: Final[str] = """
(async () => {
  const warte = () => new Promise((aufloesen) => setTimeout(aufloesen, 0));
  await warte(); await warte();
  holElement("operand-a").value = "12.5";
  holElement("operand-b").value = "4";
  holElement("operator").value = "+";
  globalThis.__calc = { status: 503, body: {}, headers: { "retry-after": "4" } };
  await sendeBerechnung({ preventDefault() {} });
  await warte();
  const banner = holElement("error-banner");
  const nachSubmit = banner.textContent;
  for (const id of ["operand-b", "operator"]) {
    for (const typ of ["input", "change"]) {
      for (const fn of holElement(id).listeners[typ] || []) fn({});
    }
  }
  const nachEingabe = banner.textContent;
  holElement("operator").value = "/";
  holElement("operand-b").value = "0";
  for (const fn of holElement("operand-b").listeners.input || []) fn({});
  const nullMeldung = banner.textContent;
  const nullGesperrt = holElement("calculate-btn").disabled;
  holElement("operand-b").value = "4";
  for (const fn of holElement("operand-b").listeners.input || []) fn({});
  const nachKorrektur = banner.textContent;
  console.log("PROBE_ERGEBNIS " + JSON.stringify(
    { nachSubmit, nachEingabe, nullMeldung, nullGesperrt, nachKorrektur }));
})().catch((fehler) => { console.error(String((fehler && fehler.stack) || fehler)); process.exit(2); });
"""


def _probe_skript() -> str:
    """Baut das Node-Skript aus DOM-Stub, Produktdateien und Treiber."""
    return "\n".join((DOM_STUB, lies_webui_datei(OTEL_PFAD), lies_webui_datei(APP_PFAD), TREIBER))


def _fuehre_probe_aus(skript: str) -> dict[str, object]:
    """Führt das Node-Skript in einem eigenen tmp-Verzeichnis unter der Git-Wurzel aus."""
    node = shutil.which("node")
    if node is None:
        pytest.fail("Node fehlt; der Laufzeit-Regressionstest braucht Node.")
    wurzel_tmp = GIT_WURZEL / "tmp"
    wurzel_tmp.mkdir(parents=True, exist_ok=True)
    verzeichnis = Path(tempfile.mkdtemp(prefix="task62-probe-", dir=wurzel_tmp))
    try:
        datei = verzeichnis / "probe.js"
        datei.write_text(skript, encoding="utf-8")
        lauf = subprocess.run(
            [node, str(datei)], capture_output=True, text=True, timeout=30, check=False
        )
    finally:
        shutil.rmtree(verzeichnis, ignore_errors=True)
    if lauf.returncode != 0:
        pytest.fail(f"Node-Probe scheiterte (Exit {lauf.returncode}): {lauf.stderr[-400:]}")
    for zeile in reversed(lauf.stdout.splitlines()):
        if zeile.startswith("PROBE_ERGEBNIS "):
            return cast("dict[str, object]", json.loads(zeile.removeprefix("PROBE_ERGEBNIS ")))
    pytest.fail("Node-Probe ohne Ergebniszeile.")


def test_fehlerbanner_bleibt_nach_503_und_eingabe() -> None:
    """F1: 503-Meldung inkl. Retry-After überlebt finally und input/change; Null-Check bleibt."""
    ergebnis = _fuehre_probe_aus(_probe_skript())
    nach_submit = cast("str", ergebnis["nachSubmit"])
    nach_eingabe = cast("str", ergebnis["nachEingabe"])
    assert "Retry-After 4" in nach_submit, "503-Meldung nach Submit verloren."
    assert nach_eingabe == nach_submit, "input/change löscht fremde Fehlermeldung."
    assert cast("str", ergebnis["nullMeldung"]) == NULL_MELDUNG
    assert cast("bool", ergebnis["nullGesperrt"]) is True
    assert cast("str", ergebnis["nachKorrektur"]) != NULL_MELDUNG, "Null-Meldung bleibt stehen."
