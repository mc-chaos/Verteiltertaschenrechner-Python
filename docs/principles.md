# Entwicklungsprinzipien

## Grundhaltung

- **KISS:** Die einfachste Lösung, die den Vertrag erfüllt, gewinnt.
- **DRY:** Gemeinsame Logik lebt in `services/shared/`, nicht dupliziert in
  `frontend` und `backend`.
- **SOLID:** Kleine, klar geschnittene Module mit expliziten Schnittstellen.
- **TDD:** RED → GREEN → Refactor. Jede fachliche Regel hat einen Test.

## Fachliche Verträge (verbindlich)

### Zahlenbereich und Präzision

- Operanden sind endliche Dezimalzahlen in `[-1e12, 1e12]`.
- Maximal 10 Nachkommastellen. `NaN`, `Inf` und Bereichsüberschreitungen werden
  abgelehnt.
- Gerechnet wird mit Python `Decimal`, aus Strings konvertiert, damit
  `0.1 + 0.2 == 0.3` gilt.

### Ergebnisformat

- Quantisierung auf maximal 10 Nachkommastellen mit `ROUND_HALF_UP`.
- Festkomma-Notation ohne nachgestellte Nullen und ohne wissenschaftliche
  Notation: `"100"`, `"0.3"`, `"-12.5"`.
- `-0` wird zu `"0"` normalisiert.

### Null-Regel

- `0` ist nur als zweiter Wert bei Division verboten (`operator == "/"` und
  `operand_b == 0`, einschließlich `-0.0`).
- In allen anderen Kombinationen ist `0` erlaubt (`5 + 0`, `0 * 7`, `0 / 5`,
  `5 - 0`).
- Abgewiesene Eingaben erzeugen keinen Datenbankeintrag.

### API- und DB-Identität

`POST /api/calculate` und der Verlaufs-Endpunkt liefern für dieselbe
`calculation_id` bitidentische Werte, weil beide aus derselben persistierten
Quelle stammen.

## Code-Konventionen

- Python 3.12, strikte Typisierung, Google-Style-Docstrings.
- Shell-Skripte mit `set -euo pipefail` und Pflicht-Header.
- Deutsche Fehlermeldungen, englische Bezeichner und Commit-Typen.
- Keine stillen Fallbacks: Fehler werden explizit behandelt und geloggt.

Siehe [`quality.md`](quality.md) für die konkreten Werkzeuge.
