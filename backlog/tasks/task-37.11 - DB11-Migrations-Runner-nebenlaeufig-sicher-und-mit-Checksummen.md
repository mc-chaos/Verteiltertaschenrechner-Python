---
id: TASK-37.11
title: 'DB11: Migrations-Runner nebenlaeufig sicher und mit Checksummen'
status: Done
assignee: []
created_date: '2026-12-18 19:33'
updated_date: '2026-12-19 04:45'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 129000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Kein Advisory Lock, keine Checksummen, Schema-Hoheit doppelt (init-Skript und Migrationen).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ein Advisory Lock schuetzt den Lauf
- [ ] #2 Bereits angewendete Dateien sind gegen Aenderung geprueft
<!-- AC:END -->
