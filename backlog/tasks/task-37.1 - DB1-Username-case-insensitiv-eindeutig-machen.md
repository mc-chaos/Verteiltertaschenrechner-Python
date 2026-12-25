---
id: TASK-37.1
title: 'DB1: Username case-insensitiv eindeutig machen'
status: Done
assignee: []
created_date: '2026-12-18 19:32'
updated_date: '2026-12-19 04:34'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 119000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: UNIQUE ist case-sensitiv, der Login sucht lower(username) - Admin und admin koennen doppelt existieren und der Index wird nicht genutzt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Name ist kanonisch gespeichert oder unique auf lower(username)
- [ ] #2 Ein Test gegen echte DB deckt Admin/admin ab
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Echter-DB-Nachweis erbracht (Wegwerf-Postgres, Migrationen 000-006): zweites Insert Admin/admin scheitert an users_username_lower_key; EXPLAIN zeigt Index Scan auf dem lower-Index.
<!-- SECTION:NOTES:END -->
