---
id: TASK-67.1.1
title: Validate OpenAI route matrix and protected-field diff
status: To Do
assignee:
  - '@validator'
created_date: '2026-12-29T21:44:09Z'
updated_date: '2026-12-29T21:44:23Z'
field_updated_at:
  content: '2026-12-29T21:44:23.673Z'
labels: []
milestone: m-2
dependencies:
  - TASK-66.1.1
references:
  - .opencode/oh-my-opencode-slim.json
  - decision-1
decisions:
  - decision-1
parent_task_id: TASK-67.1
type: task
ordinal: 238000
workflow_history:
  - at: '2026-12-29T21:44:09Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Validiere gegen die autorisierte TASK-7-Matrix und prüfe den Diff ausschließlich auf genehmigte OpenAI-Routen und sechs Marketplace-Adds. Prüfe, dass alle geschützten Bereiche unverändert sind. Erfasse für JSON-Validierung, doctor und die für die Änderung erforderlichen lokalen Qualitätsschranken nachvollziehbare Exit-0-Nachweise.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die erwartete Modell-/Fallbackmatrix und die sechs Marketplace-Adds stimmen exakt; geschützte Felder sind diff-frei.
- [ ] #2 JSON-Validierung und bash scripts/doctor.sh enden mit Exit 0 und Nachweisen.
- [ ] #3 Erforderliche lokale Qualitätsprüfungen sind mit exakten Befehlen und Exit-0-Nachweisen festgehalten.
<!-- AC:END -->
