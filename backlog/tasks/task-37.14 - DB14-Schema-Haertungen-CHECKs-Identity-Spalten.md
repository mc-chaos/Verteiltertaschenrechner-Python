---
id: TASK-37.14
title: 'DB14: Schema-Haertungen (CHECKs, Identity-Spalten)'
status: To Do
assignee: []
created_date: '2026-12-18 19:33'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 132000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Kein CHECK auf leeren Username, keine Laengenpruefung des Session-Hashes, kein CHECK expires_at > created_at.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die CHECKs sind ergaenzt
- [ ] #2 Migrationen und Tests sind gruen
<!-- AC:END -->
