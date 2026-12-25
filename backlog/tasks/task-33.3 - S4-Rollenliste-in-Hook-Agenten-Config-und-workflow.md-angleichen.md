---
id: TASK-33.3
title: 'S4: Rollenliste in Hook, Agenten-Config und workflow.md angleichen'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 06:03'
labels:
  - sicherheit
  - agenten
dependencies: []
parent_task_id: TASK-33
ordinal: 87000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: judge schreibt laut Config review/judge, fehlt aber im commit-msg-Hook; .opencode-warden darf .github/** schreiben, der Hook nur Workflows und Dependabot; .opencode-smith hat Pfade ohne Hook-Pendant.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Eine Quelle der Wahrheit fuer die Rollen-Tabelle ist benannt
- [ ] #2 Hook und Agenten-Config stimmen mit docs/workflow.md ueberein
- [ ] #3 Ein Vote-File ist entweder committbar oder die Nicht-Committbarkeit ist dokumentiert
<!-- AC:END -->
