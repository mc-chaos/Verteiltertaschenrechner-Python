---
id: TASK-27.10
title: 'Tests: Unit, Integration, E2E und Playwright'
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-17 20:04'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 47000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Alle Auth-Pfade inklusive Negativfaelle testen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Negativtests: abgelaufene Tokens, falsche Audience, falscher Issuer, fehlende Rolle.
- [x] #2 Playwright deckt Login, Session, Parallel-Isolation und die Admin-Leseregel ab.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Abschluss (Backlog-Lane): Alle Subtasks Done (27.10.1, 27.10.2). AC 1 durch 27.10.1 (Negativtests) belegt. AC 2 durch 27.10.2 belegt; Playwright-E2E-Lauf zuletzt grün (8 passed, 0 failed) nach Login/Seed-Fix.
<!-- SECTION:NOTES:END -->
