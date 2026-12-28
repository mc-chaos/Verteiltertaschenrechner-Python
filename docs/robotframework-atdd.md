# Testautomatisierung mit Robot Framework (ATDD)

[README](../README.md) → [docs/index.md](index.md) → **robotframework-atdd.md**

Optionale Acceptance-Test-Schicht für **Acceptance Test Driven Development
(ATDD)** mit [Robot Framework](https://github.com/robotframework/robotframework).
Das Projekt nutzt Robot Framework für API-nahe Akzeptanzszenarien gegen den
laufenden Container-Stack; die Haupt-Testebenen stehen in
[testing.md](testing.md).

## Idee (ATDD)

1. Akzeptanzkriterium fachlich formulieren.
2. Akzeptanztest als lesbares Robot-Szenario schreiben (zuerst rot).
3. Minimale Implementierung bauen, bis der Test grün ist.
4. Refactoren, Tests grün halten.

## Struktur im Projekt

- `tests/robot/auth.robot` — fachliche Auth-Szenarien (Login, anonyme
  Sperre, Logout, Userwechsel, getrennte Historie pro Nutzer)
- `tests/robot/resources/stack.resource` — wiederverwendbare Keywords,
  Session-Helfer und Variablen
- `pyproject.toml` — `robotframework` und `robotframework-requests` sind
  Dev-Abhängigkeiten im `.venv`
- `tmp/robot/` — Robot-Ausgaben (`log.html`, `report.html`, `output.xml`),
  git-ignoriert

Die Suite läuft nur gegen den laufenden Stack und ist über das Gate
`CALC_RUN_ROBOT=1` abgesichert; ohne Gate werden die Tests übersprungen.
Basis-URL und Zugangsdaten stammen aus der Umgebung (`WEBUI_PORT` beziehungsweise
`CALC_E2E_BASE_URL`, `SEED_USER1_PASSWORD`, `SEED_USER2_PASSWORD`).

## Ausführen

```bash
# Stack frisch aufbauen, Suite ausführen und Stack wieder abbauen
scripts/run-robot.sh

# Stack nach dem Lauf stehen lassen
scripts/run-robot.sh --keep-up
```

Das Skript baut den Stack mit `--rebuild --init-local-secrets` frisch auf,
exportiert `CALC_RUN_ROBOT=1` und ruft den Robot-Runner über
`.venv/bin/python -m robot` mit `--outputdir tmp/robot` auf. Der Exit-Status
des Robot-Laufs wird durchgereicht.

## Editor-Unterstützung

Optional: [robotframework-lsp](https://github.com/robocorp/robotframework-lsp)
ist der Language Server für Robot Framework (Autovervollständigung, Navigation,
Diagnose). Er ist in diesem Projekt nicht installiert; bei Bedarf wird er
projektlokal ergänzt:

```bash
uv add --dev robotframework-lsp
uv run robotframework_ls
```

Bezugsquelle und Aufruf pflegt [tools.md](tools.md); wie ein Language Server in
`opencode.jsonc` eingebunden wird, beschreibt [lsp.md](lsp.md).

## Neues Akzeptanzszenario ergänzen

1. Neues Szenario in `tests/robot/<feature>.robot` anlegen (oder in
   `tests/robot/auth.robot` ergänzen).
2. Fachliche Keywords und Variablen in `tests/robot/resources/*.resource`
   ergänzen oder wiederverwenden.
3. Test gegen den Stack rot sehen, dann minimale Implementierung bauen und
   erneut ausführen.
