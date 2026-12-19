---
id: TASK-36.14
title: 'OB15: Groessenlimits an otlp/pg und otlp/nginx'
status: Done
assignee: []
created_date: '2026-12-18 19:39'
updated_date: '2026-12-19 05:15'
labels:
  - observability
dependencies: []
parent_task_id: TASK-36
ordinal: 147000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Beide Receiver ohne max_request_body_size bzw. max_recv_msg_size_mib - Defaults bis ca. 20 MiB.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Beide Receiver haben explizite Limits
- [ ] #2 Ein Test belegt die Ablehnung zu grosser Payloads
<!-- AC:END -->
