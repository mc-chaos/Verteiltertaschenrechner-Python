---
id: TASK-37.10
title: 'DB10: Migrationen gegen echtes PostgreSQL testen'
status: To Do
assignee: []
created_date: '2026-12-18 19:33'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 128000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Migrationen werden nur gegen Fakes getestet - Syntax- und Lockingfehler fallen erst beim Stack-Start auf.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ein Integrationstest fuehrt die Migrationen gegen eine Wegwerf-DB aus
- [ ] #2 Er laeuft idempotent zweimal
<!-- AC:END -->
