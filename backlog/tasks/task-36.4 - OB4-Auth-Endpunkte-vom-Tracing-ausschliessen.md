---
id: TASK-36.4
title: 'OB4: Auth-Endpunkte vom Tracing ausschliessen'
status: Done
assignee: []
created_date: '2026-12-18 19:38'
updated_date: '2026-12-19 00:42'
labels:
  - observability
dependencies: []
parent_task_id: TASK-36
ordinal: 137000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Workload-Token-Refresh und JWKS-Endpunkte erzeugen periodische Wurzel-Traces.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Endpunkte sind ausgeschlossen oder mit Kontext instrumentiert
- [ ] #2 Keine periodischen Wurzel-Traces mehr
<!-- AC:END -->
