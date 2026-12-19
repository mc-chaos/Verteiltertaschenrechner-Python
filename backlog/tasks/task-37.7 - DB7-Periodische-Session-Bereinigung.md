---
id: TASK-37.7
title: 'DB7: Periodische Session-Bereinigung'
status: Done
assignee: []
created_date: '2026-12-18 19:33'
updated_date: '2026-12-19 04:44'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 125000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Abgelaufene Sessions nie gelesener Cookies bleiben dauerhaft liegen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Beim Start und periodisch werden abgelaufene Sessions geloescht
- [ ] #2 Der vorhandene Expiry-Index wird genutzt
<!-- AC:END -->
