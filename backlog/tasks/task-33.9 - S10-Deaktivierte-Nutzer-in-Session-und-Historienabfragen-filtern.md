---
id: TASK-33.9
title: 'S10: Deaktivierte Nutzer in Session- und Historienabfragen filtern'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 00:18'
labels:
  - sicherheit
  - auth
dependencies: []
parent_task_id: TASK-33
ordinal: 93000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Die Session-Abfrage filtert deaktivierte Nutzer nicht; Defense-in-Depth fuer /api/history und /api/results.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Deaktivierte Nutzer werden in der Session-Abfrage gefiltert
- [ ] #2 Ein Test deckt einen deaktivierten Nutzer mit gueltiger Session ab
<!-- AC:END -->
