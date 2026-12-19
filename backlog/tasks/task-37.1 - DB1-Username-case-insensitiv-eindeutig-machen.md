---
id: TASK-37.1
title: 'DB1: Username case-insensitiv eindeutig machen'
status: In Progress
assignee: []
created_date: '2026-12-18 19:32'
updated_date: '2026-12-19 04:24'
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
Kanonische Kleinschreibung, 409-Konflikt, Login case-insensitiv, Migration 006 (UNIQUE lower(username)) umgesetzt und committet. AC 2 (Test gegen echte DB) offen: Wegwerf-Postgres-Nachweis folgt.
<!-- SECTION:NOTES:END -->
