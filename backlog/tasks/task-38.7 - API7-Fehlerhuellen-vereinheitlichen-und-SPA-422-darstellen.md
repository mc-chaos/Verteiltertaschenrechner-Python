---
id: TASK-38.7
title: 'API7: Fehlerhuellen vereinheitlichen und SPA-422 darstellen'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 01:23'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 154000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Drei Huellen (detail, error, error.code/detail) - die SPA zeigt Validierungsfehler nur als Fallback.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Jede Schnittstelle hat eine dokumentierte Huelle
- [ ] #2 Die SPA rendert 422-Details
- [ ] #3 Workload-Token nutzt das OAuth-Format
<!-- AC:END -->
