---
id: TASK-37.3
title: 'DB3: Admin-Historie per LATERAL statt Window ueber alle Zeilen'
status: Done
assignee: []
created_date: '2026-12-18 19:32'
updated_date: '2026-12-19 04:34'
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
LATERAL-Query; Äquivalenz auf Wegwerf-Postgres belegt (35 Zeilen, 5 Eigentuemer, identische 30 Ergebniszeilen per diff). Nebenbefund: die alte Query hatte einen Latent-Bug (id im CTE fehlte) und wurde bei der Gelegenheit behoben.
<!-- SECTION:NOTES:END -->
