---
id: TASK-39.4
title: 'V4: OtelGateway.forward_traces entfernen'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 00:42'
labels:
  - vereinfachung
  - code
dependencies: []
parent_task_id: TASK-39
ordinal: 170000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Nur Tests rufen den Wrapper auf; Produktion nutzt forward_signal (ca. -28 Zeilen).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Nutzen ist mit Messgroesse belegt
- [ ] #2 Alle Tests bleiben gruen
<!-- AC:END -->
