---
id: TASK-37.4
title: 'DB4: FK-Beziehung calculations zu users klaeren'
status: Done
assignee: []
created_date: '2026-12-18 19:32'
updated_date: '2026-12-19 05:09'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 122000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: owner_sub ist ohne FK - Kontoloeschung hinterlaesst Waisen und eine zurueckgesetzte Sequenz koennte fremde Historie zuteilen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Entscheidung ist dokumentiert und umgesetzt
- [ ] #2 Ein Test deckt Kontoloeschung ab
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Kein FK bewusst: TEXT-owner_sub mit admin-Altzeilen, Historie ueberlebt Kontoloeschung, BIGSERIAL-IDs werden nicht wiederverwendet. Doku in auth.md; Integrationstest gegen Wegwerf-Postgres (3 passed).
<!-- SECTION:NOTES:END -->
