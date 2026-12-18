---
id: TASK-33.6
title: 'S7: OTLP-Client-Secret je Workload und Rate-Limit am Token-Endpunkt'
status: To Do
assignee: []
created_date: '2026-12-18 19:18'
labels:
  - sicherheit
  - auth
dependencies: []
parent_task_id: TASK-33
ordinal: 90000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Ein statisches Client-Secret fuer alle Sender, keine Rotation, kein Brute-Force-Limit am Token-Endpunkt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Credentials sind je Workload getrennt oder rotierbar
- [ ] #2 Der Token-Endpunkt ist rate-limitiert
<!-- AC:END -->
