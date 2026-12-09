---
id: TASK-20.9
title: Qualitaetsschranken und E2E-Lauf
status: In Progress
assignee:
  - '@validator'
created_date: '2026-12-09 20:19'
updated_date: '2026-12-09 20:49'
labels: []
dependencies: []
parent_task_id: TASK-20
ordinal: 29000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Vollstaendige Pruefung des neuen Stands einschliesslich Stack-Lauf.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 ruff, pyright, pytest, shellcheck, yamllint, taplo, bats und doctor.sh sind gruen
- [ ] #2 Der E2E-Lauf gegen den laufenden Stack ist gruen
<!-- AC:END -->
