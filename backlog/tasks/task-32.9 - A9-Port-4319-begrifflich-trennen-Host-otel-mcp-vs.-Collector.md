---
id: TASK-32.9
title: 'A9: Port 4319 begrifflich trennen (Host otel-mcp vs. Collector)'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-19 02:58'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 102000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Der Host-Debugdienst und der Collector-Eingang nutzen beide 4319 - Verwechslungsgefahr.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Dokumentation nennt Host-Port und Container-Port stets getrennt
- [ ] #2 Ein kuenftiger Konflikt ist ausgeschlossen oder begruendet
<!-- AC:END -->
