---
id: TASK-62
title: 'Restart v2: WebUI (zweigeteilte Oberflaeche) und Nginx-Proxy'
status: To Do
assignee: []
created_date: '2026-12-28T20:10:21Z'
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
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Frontend/WebUI-Inkrement 3 (abhaengig von TASK-61). Basis: Spezifikationen unter docs/superpowers/specs/, docs/architecture.md, docs/auth.md. In einem Worktree/Branch per TDD: statische WebUI (HTML/CSS/JS) mit horizontal geteilter Oberflaeche (Eingabe/Ergebnis oben, Historie mit Zeitstempel unten), Login/Logout, Rollen-UI (user/admin inkl. Benutzerverwaltung), stabile DOM-Selektoren fuer E2E, Fehleranzeigen (422/401/403/429/503), Anzeige der Geschichte gemaess Rollenregel; Nginx-Konfiguration als Reverse-Proxy (/api/* und /otel/v1/* an frontend, /auth/* und uebrige /otel/-Pfade 404, statische Dateien) sowie no-store/no-cache-Regeln an die Trace-Injektion. Out of scope: BFF-Logik (TASK-60/61), Compose/Collector/E2E (TASK-63).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Tests fuer WebUI-Struktur/DOM-Selektoren und Nginx-Konfiguration an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert WebUI und Nginx-Konfiguration bis GREEN, ohne Prover-Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->
