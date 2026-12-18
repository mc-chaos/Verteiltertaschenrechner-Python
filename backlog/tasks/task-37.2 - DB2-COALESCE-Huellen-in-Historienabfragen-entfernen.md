---
id: TASK-37.2
title: 'DB2: COALESCE-Huellen in Historienabfragen entfernen'
status: To Do
assignee: []
created_date: '2026-12-18 19:32'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 120000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: owner_sub ist seit Migration 003 NOT NULL - COALESCE(owner_sub,'admin') ist toter Code und verhindert die Indexnutzung.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Abfragen nutzen owner_sub direkt
- [ ] #2 EXPLAIN ANALYZE belegt die Indexnutzung
<!-- AC:END -->
