---
id: TASK-37.2
title: 'DB2: COALESCE-Huellen in Historienabfragen entfernen'
status: Done
assignee: []
created_date: '2026-12-18 19:32'
updated_date: '2026-12-19 05:15'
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
EXPLAIN ANALYZE auf 20k Zeilen/50 Eigentuemer: User-Query Index Scan (idx_calculations_owner_created_at_desc, 0,1 ms); Admin-LATERAL Seq Scan nur fuer SELECT DISTINCT owner_sub, Top-10-Lookups per Index Scan, 64 ms.
<!-- SECTION:NOTES:END -->
