---
id: TASK-38.16
title: 'API16: Username-Validierung strippen und DB-CHECK'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 01:35'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 163000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Ein Name aus Leerzeichen erzeugt ein Konto mit leerem Namen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Validator strippt und verlangt min_length 1
- [ ] #2 Die DB hat CHECK username <> ''
<!-- AC:END -->
