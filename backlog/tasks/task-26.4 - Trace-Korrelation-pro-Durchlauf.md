---
id: TASK-26.4
title: Trace-Korrelation pro Durchlauf
status: To Do
assignee: []
created_date: '2026-12-15 18:07'
labels: []
dependencies: []
parent_task_id: TASK-26
ordinal: 40000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Genau einen korrelierten Trace pro vollstaendigem Durchlauf nachweisen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Genau ein Trace pro Durchlauf; eine neue Berechnung tauscht die TraceID global aus.
- [ ] #2 Die Kette Playwright -> WebUI (Nginx) -> Browser-JS -> Frontend -> Backend (SOAP) -> calcops -> DB -> MQ -> Frontend -> WebUI ist im Trace abgedeckt.
<!-- AC:END -->
