---
id: TASK-51
title: 'Abgleich _tpl_Project: AGENTS.md an Template-Struktur und Regeln angleichen'
status: Done
assignee: []
created_date: '2026-12-28T12:22:44Z'
updated_date: '2026-12-28T13:35:38Z'
field_updated_at:
  status: '2026-12-28T13:35:38.937Z'
  content: '2026-12-28T13:35:38.937Z'
labels: []
dependencies: []
priority: high
type: docs
ordinal: 212000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
  - at: '2026-12-28T13:35:38Z'
    from: To Do
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
AGENTS.md hat 100 Zeilen, das Template 568 (Abschnitte 0 bis 6 plus Referenzen). Es fehlen viele Template-Regeln: Abschnitt 0 Orchestrator-Grenzen/Schreibhoheit und Backlog-CLI-Recht im Detail, Sicherheit, Ablage von Agents und Agent Skills, Sprache und Dokumentation, Qualitaet und Task-Management inkl. Spec vor Code, Definition of Done, Gate-Kette (Test, Judge, Devil, Review, Dokumentation, Merge), Council-Ablauf (Ticket, Rundruf, Frist, Auswertung, Ablage), Mensch-Assignee fuer Fragen, Klaerungspflicht vor dem Projektstart, GitHub-Repo-Einrichtung (delete_branch_on_merge, Wiki aus, Beschreibung, Topics), Freigabe von Rollen- und Berechtigungserweiterungen, X-Forwarded-For. Ausserdem widerspricht die Aussage 'veroeffentlicht wird ausschliesslich main per bewusstem Push auf Anweisung des Menschen' dem E2-Beschluss; TASK-47 deckt Sync/Push-Hook ab, die AGENTS-Anpassung muss dazu passen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 AGENTS.md folgt der Template-Struktur (Abschnitte 0 bis 6 plus Referenzen) oder weicht begruendet ab
- [x] #2 fehlende Regeltexte aus dem Template uebernommen und an Python angepasst
- [x] #3 Widerspruch zur E2-Push-Regel beseitigt, mit TASK-47 abgestimmt
- [x] #4 CHANGELOG aktualisiert, Doku-Gates gruen
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umgesetzt in Commits e65d1a6, 4b13c08, 253e58d, d7f5724, 529ef54; PR #24, Merge 14324c6. AGENTS.md an Template-Struktur (Abschnitte 0-6 + Referenzen) angeglichen, deutsch, Python/uv/Podman-Bezug; E2-Sync 0/0 und normaler Push, PR-Pflicht fuer main, 090-main-commit-guard, Backlog-/Worktree-Regeln, Gate-Kette, Council/Bus/Reload, X-Forwarded-For; Rechte-/Schreibrechte mit opencode.jsonc, docs/workflow.md, docs/agents.md abgeglichen; WebUI-Port 8110, docs/quality-Gate skills-review-check und SECURITY.md-Wortlaut korrigiert. Validator: 12/12 Gates Exit 0 (46 Bats, pytest 708, ruff/format, pyright 0, shellcheck 0, taplo, yamllint, check-docs --strict 577, doctor 58 ok/0 Fehler); Nachvalidierung gruen.
<!-- SECTION:NOTES:END -->
