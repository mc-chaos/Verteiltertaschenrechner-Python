---
id: TASK-37.14
title: 'DB14: Schema-Haertungen (CHECKs, Identity-Spalten)'
status: Done
assignee: []
created_date: '2026-12-18 19:33'
updated_date: '2026-12-19 05:04'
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Migration 007 mit id_hash-SHA256-CHECK und expires_at > created_at; auf Wegwerf-Postgres verifiziert (zweiter Lauf folgenlos, ungueltige Zeilen abgelehnt).
<!-- SECTION:NOTES:END -->
