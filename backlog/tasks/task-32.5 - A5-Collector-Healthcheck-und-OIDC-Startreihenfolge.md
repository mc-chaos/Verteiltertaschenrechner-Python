---
id: TASK-32.5
title: 'A5: Collector-Healthcheck und OIDC-Startreihenfolge'
status: To Do
assignee: []
created_date: '2026-12-18 19:20'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 98000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Der Collector hat keinen Healthcheck obwohl die health_check-Extension auf 13133 existiert; die Abhaengigkeit zum OIDC-Issuer frontend ist ungeklaert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Collector hat einen Healthcheck auf 13133
- [ ] #2 Das Start-/Retry-Verhalten ist dokumentiert
<!-- AC:END -->
