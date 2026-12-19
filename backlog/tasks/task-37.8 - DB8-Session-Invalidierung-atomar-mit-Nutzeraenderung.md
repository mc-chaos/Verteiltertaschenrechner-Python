---
id: TASK-37.8
title: 'DB8: Session-Invalidierung atomar mit Nutzeraenderung'
status: Done
assignee: []
created_date: '2026-12-18 19:33'
updated_date: '2026-12-19 05:02'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 126000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: update und delete_for_user laufen als zwei Autocommits - eine gueltige Session kann bei Fehler ueberleben.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Beides laeuft in einer Transaktion oder per DB-Trigger
- [ ] #2 Ein Test deckt den Fehlerfall ab
<!-- AC:END -->
