---
id: TASK-38.8
title: 'API8: OTLP-Proxy reicht Antwortbody und Content-Encoding durch'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 01:03'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 155000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Der Proxy verwirft Collector-Antwort und Header - gzip-kodierte Payloads werden ohne Header weitergegeben.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Content-Encoding wird durchgereicht oder mit 415 abgelehnt
- [ ] #2 Der Upstream-Body kommt beim Client an
<!-- AC:END -->
