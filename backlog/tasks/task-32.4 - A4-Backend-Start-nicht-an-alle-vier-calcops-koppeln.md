---
id: TASK-32.4
title: 'A4: Backend-Start nicht an alle vier calcops koppeln'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-19 02:27'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 97000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: backend depends_on alle calcops service_healthy widerspricht ADR-006 (Unabhaengigkeit der Rechendienste).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ein kranker calcops blockiert den Stack-Start nicht
- [ ] #2 Laufzeitfehler laufen in den dokumentierten Fehler-Stream
<!-- AC:END -->
