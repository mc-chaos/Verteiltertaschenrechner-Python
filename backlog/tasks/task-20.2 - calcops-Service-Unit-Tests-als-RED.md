---
id: TASK-20.2
title: 'calcops-Service: Unit-Tests als RED'
status: In Progress
assignee:
  - '@prover'
created_date: '2026-12-09 20:18'
updated_date: '2026-12-09 20:25'
labels: []
dependencies: []
parent_task_id: TASK-20
ordinal: 22000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Fehlschlagende Unit-Tests fuer den neuen Microservice, bevor Implementierung existiert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 tests/unit/test_calcops_api.py deckt Erfolg, Validierung, Division durch Null, Formatierung und Healthcheck ab
- [ ] #2 Die Tests schlagen ohne Implementierung fehl und der Fehlschlag ist belegt
<!-- AC:END -->
