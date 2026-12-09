---
id: TASK-20.5
title: 'Backend-Dispatch: Client, Worker-Umbau und Konfiguration'
status: In Progress
assignee:
  - '@smith'
created_date: '2026-12-09 20:18'
updated_date: '2026-12-09 20:32'
labels: []
dependencies: []
parent_task_id: TASK-20
ordinal: 25000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Das Backend ruft je nach Operator den passenden Microservice auf und berechnet nicht mehr selbst.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 services/backend enthaelt einen HTTP-Client mit Retry und Backoff
- [ ] #2 Der Worker ruft den Client statt compute_result auf und behaelt die Reihenfolge Rechnung dann DB dann MQ
<!-- AC:END -->
