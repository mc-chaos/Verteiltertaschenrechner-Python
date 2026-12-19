---
id: TASK-36.13
title: 'OB14: Workload-Token ueber Klartext-HTTP dokumentieren'
status: Done
assignee: []
created_date: '2026-12-18 19:39'
updated_date: '2026-12-19 01:04'
labels:
  - observability
dependencies: []
parent_task_id: TASK-36
ordinal: 146000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Der Token-Abruf samt Client-Secret laeuft ueber http://frontend:8000 - nicht als Restrisiko benannt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Das Restrisiko ist in ADR-012 oder security.md dokumentiert oder TLS ist umgesetzt
- [ ] #2 Die Begruendung (kurzlebig, internes Netz) steht dabei
<!-- AC:END -->
