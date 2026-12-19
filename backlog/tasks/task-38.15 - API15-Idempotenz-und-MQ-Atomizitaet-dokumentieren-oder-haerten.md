---
id: TASK-38.15
title: 'API15: Idempotenz und MQ-Atomizitaet dokumentieren oder haerten'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 03:48'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 162000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: POST /api/calculate ist nicht idempotent, 504 kann trotz spaeter persistiertem Ergebnis kommen, XADD+EXPIRE laufen nicht atomar.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Mindest-einmal-Semantik ist dokumentiert oder ein Idempotency-Key umgesetzt
- [ ] #2 XADD und EXPIRE sind atomar
<!-- AC:END -->
