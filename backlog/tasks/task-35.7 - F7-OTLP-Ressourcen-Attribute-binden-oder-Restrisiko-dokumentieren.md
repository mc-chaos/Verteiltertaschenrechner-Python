---
id: TASK-35.7
title: 'F7: OTLP-Ressourcen-Attribute binden oder Restrisiko dokumentieren'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-18 19:55'
labels:
  - sicherheit
  - threat-model
dependencies: []
parent_task_id: TASK-35
ordinal: 84000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Das OTLP-Token prueft nur aud - jeder eingeloggte Nutzer kann beliebige Ressourcen-Attribute einspeisen. Der Collector erzwingt keine Allow-List.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Council-Entscheidung ist umgesetzt: Allow-List im Collector oder dokumentiertes Restrisiko
- [ ] #2 Die Entscheidung ist in docs/security.md nachvollzogen
<!-- AC:END -->
