---
id: TASK-38.3
title: 'API3: Login-Limit pro Client-Adresse (ueberschneidet sich mit TASK-35.2)'
status: Done
assignee: []
created_date: '2026-12-18 19:41'
updated_date: '2026-12-19 05:36'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 150000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Kein X-Forwarded-For im Proxy - alle Browser teilen eine Adresse. Siehe TASK-35.2.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Topologie ist entschieden (Proxy-Header oder globale Doku)
- [ ] #2 Ein Test deckt die Topologie ab
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Duplikat von TASK-35.2 (Done): Login-Limit ist global pro Benutzername dokumentiert, exponentieller Backoff umgesetzt. Keine Per-Client-Umsetzung, da der Proxy keine Client-Adresse weiterreicht.
<!-- SECTION:NOTES:END -->
