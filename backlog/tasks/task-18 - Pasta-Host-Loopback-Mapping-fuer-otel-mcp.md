---
id: TASK-18
title: Pasta-Host-Loopback-Mapping fuer otel-mcp
status: Done
assignee: []
created_date: '2026-12-06'
updated_date: '2026-12-06'
labels:
  - stack
  - otel
milestone: m-0
dependencies: []
ordinal: 18000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der Compose-Stack mappt pasta host.containers.internal auf den Host-Loopback, damit der schaltbare otel-mcp-Debug-Exporter vom Collector aus erreichbar ist. Umgesetzt im Branch fix/TASK-13-pasta-loopback, Commit 66c25d9, gemergt vor Milestone 1.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 host.containers.internal zeigt im Container auf den Host-Loopback
- [ ] #2 Der otel-mcp-Debug-Exporter ist vom Collector aus erreichbar, wenn er eingeschaltet ist
<!-- AC:END -->
