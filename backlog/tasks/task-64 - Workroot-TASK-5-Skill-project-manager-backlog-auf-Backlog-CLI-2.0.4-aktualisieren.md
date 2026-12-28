---
id: TASK-64
title: >-
  Workroot TASK-5: Skill project-manager-backlog auf Backlog-CLI 2.0.4
  aktualisieren
status: Done
assignee: []
created_date: '2026-12-28T20:13:25Z'
updated_date: '2026-12-28T20:20:17Z'
field_updated_at:
  status: '2026-12-28T20:20:17.677Z'
  content: '2026-12-28T20:20:17.677Z'
labels: []
dependencies: []
references:
  - .agents/skills/project-manager-backlog/SKILL.md
priority: high
type: chore
ordinal: 225000
workflow_history:
  - at: '2026-12-28T20:13:25Z'
    status: To Do
  - at: '2026-12-28T20:13:36Z'
    from: To Do
    status: In Progress
  - at: '2026-12-28T20:20:17Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-5: Skill .agents/skills/project-manager-backlog/SKILL.md auf Fassung aus _tpl_Project main ee06eb6 aktualisieren (Backlog-CLI 2.0.4: Task/Q&A/Doc/Decision/Draft, Suche/Filter/Paging/JSON/Flow/Statistics, ask/answer/promote-answer, --take-over/--final-summary/--add-modified-file/--append-plan, Records/Lifecycle, korrigierte Befehle, Wrapper-Abschnitt scripts/backlog.sh). CHANGELOG-Eintrag; Worktree/Branch/PR/Gates/Sync/Done; Belege an Workroot melden.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Skill-Datei auf Stand _tpl_Project ee06eb6 aktualisiert; Wrapper-Abschnitt scripts/backlog.sh erhalten; projektspezifische Zusatzregeln erhalten
- [x] #2 CHANGELOG-Eintrag ergaenzt; Pflichtgates gruen (ruff/format, pyright, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [x] #3 Worktree/Branch, PR/CI/Merge, Sync 0/0, Worktree aufgeraeumt, Task Done, Belege an Workroot gemeldet
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-64 abgeschlossen (2026-12-28): Workroot TASK-5 umgesetzt. Skill .agents/skills/project-manager-backlog/SKILL.md byte-identisch auf _tpl_Project ee06eb6 (Backlog-CLI 2.0.4, +469/-222, Wrapper-Abschnitt scripts/backlog.sh enthalten), CHANGELOG-Eintrag; Commit 3b9b1b5, PR #46, Merge b045008; 13 Gates + Validator gruen (320 Tests); Sync 0/0, Worktree/Branch aufgeraeumt.
<!-- SECTION:NOTES:END -->
