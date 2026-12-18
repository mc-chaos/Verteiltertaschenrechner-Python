---
id: TASK-36.10
title: 'OB11: E2E prueft die Annahme der Browser-OTLP-Payloads nicht'
status: To Do
assignee: []
created_date: '2026-12-18 19:39'
labels:
  - observability
dependencies: []
parent_task_id: TASK-36
ordinal: 143000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Nur der Request-Body wird geprueft, nicht der HTTP-Status; die Health-Pruefung ist aggregiert ueber alle Receiver.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der OTLP-POST wird mit 2xx-Erwartung geprueft
- [ ] #2 Die Receiver sind pro Dienst unterscheidbar
<!-- AC:END -->
