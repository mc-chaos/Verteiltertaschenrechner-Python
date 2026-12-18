---
id: TASK-37.3
title: 'DB3: Admin-Historie per LATERAL statt Window ueber alle Zeilen'
status: To Do
assignee: []
created_date: '2026-12-18 19:32'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 121000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Die Admin-Abfrage liest heute die komplette Tabelle (ROW_NUMBER ueber alles).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Abfrage nutzt Top 10 je Eigentuemer per LATERAL
- [ ] #2 Die Ergebnisliste bleibt identisch (max 30)
<!-- AC:END -->
