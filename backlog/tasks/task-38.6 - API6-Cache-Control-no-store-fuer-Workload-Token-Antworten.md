---
id: TASK-38.6
title: 'API6: Cache-Control no-store fuer Workload-Token-Antworten'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 00:51'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 153000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: token-exchange setzt no-store, workload-token nicht (RFC 6749).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Beide Token-Endpunkte setzen Cache-Control no-store und Pragma no-cache
- [ ] #2 Ein Test deckt die Header ab
<!-- AC:END -->
