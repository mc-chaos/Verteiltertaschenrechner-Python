---
id: TASK-38.4
title: 'API4: Username-Unique case-insensitiv (ueberschneidet sich mit TASK-37.1)'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 04:24'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 151000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Login sucht lower(username), UNIQUE ist case-sensitiv - Admin und admin koennen doppelt existieren.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Unique-Index auf lower(username) oder kanonische Speicherung
- [ ] #2 Ein Admin-Anlegen eines case-Varianten-Duplikats liefert 409
<!-- AC:END -->
