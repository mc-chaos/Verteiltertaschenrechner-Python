---
id: TASK-38.5
title: 'API5: JWKS-Abruf asynchron und begrenzt (ueberschneidet sich mit TASK-35.5)'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 04:08'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 152000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Der synchrone httpx.get im async-Handler blockiert den Event-Loop und laeuft pro unbekanntem kid.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Asynchroner Client mit Cooldown oder Negativ-Cache
- [ ] #2 Das JWKS wird beim Start vorgeladen
<!-- AC:END -->
