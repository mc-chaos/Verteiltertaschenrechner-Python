---
id: TASK-33.7
title: 'S8: Body-Groessenlimit fuer Token-Endpunkte'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 00:18'
labels:
  - sicherheit
  - api
dependencies: []
parent_task_id: TASK-33
ordinal: 91000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: /auth/token-exchange und /auth/workload-token lesen unbegrenzte Bodies - Speicher-DoS aus dem core_net.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Beide Endpunkte haben ein Groessenlimit
- [ ] #2 Ein Test belegt die 413-Antwort
<!-- AC:END -->
