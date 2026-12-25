---
id: TASK-32.7
title: 'A7: otlp/pg auf DB-Telemetrie begrenzen'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-19 03:10'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 100000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: otlp/pg ist in allen drei Pipelines, architecture.md sagt ausschliesslich DB-Telemetrie; pg_otel exportiert nur Traces und Logs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Collector nimmt ueber otlp/pg nur das an, was pg_otel sendet
- [ ] #2 architecture.md und Konfiguration stimmen ueberein
<!-- AC:END -->
