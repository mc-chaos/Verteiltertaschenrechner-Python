---
id: TASK-33.6
title: 'S7: OTLP-Client-Secret je Workload und Rate-Limit am Token-Endpunkt'
status: In Progress
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 00:24'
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
AC #2 erledigt: per-Subjekt-Rate-Limit (MintRateLimiter) am /auth/token-exchange mit 429/Retry-After. AC #1 (OTLP-Client-Credentials je Workload/rotierbar) noch offen.
<!-- SECTION:NOTES:END -->
