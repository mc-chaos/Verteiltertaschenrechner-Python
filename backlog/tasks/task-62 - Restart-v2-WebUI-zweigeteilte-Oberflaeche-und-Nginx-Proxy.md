---
id: TASK-62
title: 'Restart v2: WebUI (zweigeteilte Oberflaeche) und Nginx-Proxy'
status: Done
assignee: []
created_date: '2026-12-28T20:10:21Z'
updated_date: '2026-12-29T01:18:40Z'
field_updated_at:
  content: '2026-12-29T01:18:40.047Z'
  status: '2026-12-29T01:18:40.047Z'
labels: []
dependencies:
  - TASK-61
references:
  - docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md
  - docs/auth.md
  - docs/architecture.md
priority: high
type: feature
ordinal: 223000
workflow_history:
  - at: '2026-12-28T20:10:21Z'
    status: To Do
  - at: '2026-12-29T01:18:40Z'
    from: To Do
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Frontend/WebUI-Inkrement 3 (abhaengig von TASK-61). Basis: Spezifikationen unter docs/superpowers/specs/, docs/architecture.md, docs/auth.md. In einem Worktree/Branch per TDD: statische WebUI (HTML/CSS/JS) mit horizontal geteilter Oberflaeche (Eingabe/Ergebnis oben, Historie mit Zeitstempel unten), Login/Logout, Rollen-UI (user/admin inkl. Benutzerverwaltung), stabile DOM-Selektoren fuer E2E, Fehleranzeigen (422/401/403/429/503), Anzeige der Geschichte gemaess Rollenregel; Nginx-Konfiguration als Reverse-Proxy (/api/* und /otel/v1/* an frontend, /auth/* und uebrige /otel/-Pfade 404, statische Dateien) sowie no-store/no-cache-Regeln an die Trace-Injektion. Out of scope: BFF-Logik (TASK-60/61), Compose/Collector/E2E (TASK-63).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prover legt zuerst Tests fuer WebUI-Struktur/DOM-Selektoren und Nginx-Konfiguration an; RED-Nachweis vor Implementierung versioniert
- [x] #2 Smith implementiert WebUI und Nginx-Konfiguration bis GREEN, ohne Prover-Tests zu veraendern
- [x] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [x] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Abschluss 2026-12-29: Commits 1dcd019 (RED-Tests prover), bf2cd77 (RED-Nachweis governance), 94bcfec (Implementierung smith), fe3e573 (Regressionstests prover), 351b75e (Smith-Fix), 4bb8402 (Doku governance), 80efd05 (F1-Regressionstest prover), f3d1165 (F1-Fix smith), 502387b (F2-Doku governance); PR #52, Merge d08ac94; 737 Unit-Tests, 13/13 Gates; Validator GRUEN nach ROT (F1 Fehlerbanner, F2 Testzahl); Sync 0 0; Worktree und Branch aufgeraeumt; F3 /api/health-Collector-Felder offen fuer TASK-63.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: validator
created: 2026-12-29T01:06:59Z

---

Votum: ROT (unabhaengige Validierung 2026-12-29, Worktree feature/TASK-62-restart-v2-webui-nginx, HEAD 4bb8402, Basis 66f5108). Gates: 13/13 gruen, Exit 0; pytest 736 passed; ruff, format, pyright 0; shellcheck, taplo, yamllint, bats 22 ok, check-docs, skills-review, doctor.sh, uv lock, diff-check ok; keine .sh/.json geaendert. Befund F1 mittel: app.js sendeBerechnung zeigt Fehlermeldungen, ruft im finally aber pruefeNullDivisor auf; dessen else-Zweig setzt error-banner.textContent leer. Damit werden alle Berechnungsfehler (422/429/502/503/504 inklusive Retry-After-Anzeige) sofort geloescht; im Node-Probe mit 503 und Retry-After 4 blieb error-banner leer. Ursache app.js Zeilen 257-271 und 313-317; statische Tests decken das nicht ab. Befund F2 leicht: README und docs/auth.md nennen 726 Unit-Tests fuer TASK-62, tatsaechlich sind es 736 inklusive 10 Regressionstests (fe3e573). Commit-Rollen/Scopes sauber (prover tests/unit, governance RED-Nachweis/Doku, smith services/webui, Trailer Role/Task); RED-Nachweis 76 failed/650 passed plausibel; Doku zu F3 /api/health ohne Collector-Felder ehrlich offen fuer TASK-63; TLS-Konvention 8110 dokumentiert; Specs/ADRs unveraendert.

---

author: validator
created: 2026-12-29T01:15:56Z

---

Votum: GRUEN (Nachvalidierung 2026-12-29, Worktree feature/TASK-62-restart-v2-webui-nginx, HEAD 502387b, Basis 66f5108; neue Commits 80efd05 prover, f3d1165 smith, 502387b governance). Gates: 13/13 gruen, Exit 0; pytest 737 passed; ruff, ruff format, pyright 0; shellcheck, taplo, yamllint, bats 22 ok, check-docs, skills-review, doctor.sh, uv lock, diff-check ok. F1 als behoben bestaetigt: pruefeNullDivisor leert das error-banner nur noch bei exakter Null-Divisor-Meldung; unabhaengige Node-Laufzeitprobe auf HEAD zeigt 503 mit Retry-After 4 bleibt nach Submit und input/change sichtbar, alle Status 401/403/422/429/502/503/504 bleiben erhalten, / mit 0 setzt Meldung und deaktiviert Button, gueltige Eingabe entfernt genau die Null-Meldung. F2 als behoben bestaetigt: README und docs/auth.md nennen 737 Unit-Tests, keine TASK-62-Doku-Stelle mehr mit 726. Commit-Rollen/Scopes sauber: 80efd05 nur tests/unit/test_webui_flows.py (prover), f3d1165 nur services/webui/static/app.js (smith), 502387b nur README.md/docs/auth.md (governance); Trailer Role und Task vorhanden. Keine neuen Befunde; F3/offene Punkte weiterhin ehrlich in der Doku als TASK-63/offen ausgewiesen.

---
<!-- COMMENTS:END -->
