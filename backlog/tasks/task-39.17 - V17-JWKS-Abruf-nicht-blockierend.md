---
id: TASK-39.17
title: 'V17: JWKS-Abruf nicht blockierend'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 04:08'
labels:
  - vereinfachung
  - laufzeit
dependencies: []
parent_task_id: TASK-39
ordinal: 183000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Synchroner httpx.get blockiert den Event-Loop bis zu 1 s (ueberschneidet sich mit TASK-35.5).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Nutzen ist mit Messgroesse belegt
- [ ] #2 Alle Tests bleiben gruen
<!-- AC:END -->
