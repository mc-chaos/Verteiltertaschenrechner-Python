---
id: TASK-37.12
title: 'DB12: Ungenutzten Index und toten History-Reader entfernen'
status: Done
assignee: []
created_date: '2026-12-18 19:33'
updated_date: '2026-12-19 00:51'
labels:
  - datenbank
dependencies: []
parent_task_id: TASK-37
ordinal: 130000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: fetch_latest_ten ist nicht verdrahtet und der created_at-Index kostet jeden INSERT.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Toter Code und Index sind entfernt oder begruendet
- [ ] #2 Alle Tests bleiben gruen
<!-- AC:END -->
