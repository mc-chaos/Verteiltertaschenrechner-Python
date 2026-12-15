---
id: TASK-27.3
title: Datenmodell und Migration fuer owner und status
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-15 18:25'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 40000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Tabelle calculations um owner_sub, owner_name und status erweitern, Bestandsdaten migrieren, Leseregeln umsetzen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Migration legt owner_sub, owner_name und status sowie den Index (owner_sub, created_at DESC, id DESC) an.
- [ ] #2 Herrenlose Alt-Eintraege werden admin zugeordnet.
- [ ] #3 unit-Tests decken Migration und Leseregeln ab (user nur eigene, admin Union).
<!-- AC:END -->
