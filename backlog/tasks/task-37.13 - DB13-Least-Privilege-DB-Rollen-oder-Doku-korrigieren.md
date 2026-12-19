---
id: TASK-37.13
title: 'DB13: Least-Privilege-DB-Rollen oder Doku korrigieren'
status: Done
assignee: []
created_date: '2026-12-18 19:33'
updated_date: '2026-12-19 05:02'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 131000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Die App nutzt den Init-Superuser, security.md behauptet Least Privilege.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Getrennte Rollen mit Grants sind eingerichtet oder die Doku ist korrigiert
- [ ] #2 search_path ist gepinnt
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Doku auf Ist-Stand korrigiert (App = Init-Superuser, otel_monitor read-only); search_path = public, pg_catalog auf Wegwerf-Postgres verifiziert.
<!-- SECTION:NOTES:END -->
