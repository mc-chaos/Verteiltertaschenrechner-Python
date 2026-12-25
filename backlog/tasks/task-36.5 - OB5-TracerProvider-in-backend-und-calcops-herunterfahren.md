---
id: TASK-36.5
title: 'OB5: TracerProvider in backend und calcops herunterfahren'
status: Done
assignee: []
created_date: '2026-12-18 19:38'
updated_date: '2026-12-19 00:42'
labels:
  - observability
dependencies: []
parent_task_id: TASK-36
ordinal: 138000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Nur das Frontend ruft provider.shutdown() - gepufferte Spans gehen beim Prozessende verloren.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Beide Lifespans fahren selbst erzeugte TracerProvider herunter
- [ ] #2 Ein Test deckt den Shutdown ab
<!-- AC:END -->
