---
id: TASK-26.2
title: Vier Playwright-Durchlaeufe mit Zufallszahlen
status: To Do
assignee: []
created_date: '2026-12-15 18:07'
labels: []
dependencies: []
parent_task_id: TASK-26
ordinal: 38000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Die vier Rechenarten mit zufaelligen Operanden end-to-end pruefen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 scripts/run-e2e.sh endet mit Exit-Code 0 und fuehrt je einen Durchlauf fuer +, -, * und / aus.
- [ ] #2 Jeder Durchlauf zeigt das korrekte Ergebnis in der WebUI und einen fehlerfreien Telemetrie-Zustand (accepted_spans > 0, failed_spans == 0).
<!-- AC:END -->
