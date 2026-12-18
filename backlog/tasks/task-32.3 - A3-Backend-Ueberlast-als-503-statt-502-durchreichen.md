---
id: TASK-32.3
title: 'A3: Backend-Ueberlast als 503 statt 502 durchreichen'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-18 19:38'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 96000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Der dokumentierte 503-Server-Fault des Backends wird im Frontend als 502 abgebildet - die Ueberlastsemantik ist extern unsichtbar. In Bearbeitung: RED-Test laeuft.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ein Server-Fault des Backends liefert 503 mit Retry-After
- [ ] #2 Client-Faults bleiben unveraendert
<!-- AC:END -->
