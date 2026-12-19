---
id: TASK-32.8
title: 'A8: Historien-Statusregeln und Legacy-Eigentuemer klaeren'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-19 03:27'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 101000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: error/timeout-Zeilen werden nie persistiert - die dokumentierten Sichtbarkeitsregeln greifen nie; Altzeilen mit Eigentuemer admin sind keiner Nutzer-ID zugeordnet; COALESCE ist nach Migration 003 toter Code.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Statuswerte sind entweder erreicht oder als reserviert dokumentiert
- [ ] #2 COALESCE ist entfernt oder Altzeilen sind migriert
<!-- AC:END -->
