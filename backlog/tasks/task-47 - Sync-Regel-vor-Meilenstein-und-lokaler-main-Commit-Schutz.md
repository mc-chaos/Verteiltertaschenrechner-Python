---
id: TASK-47
title: Sync-Regel vor Meilenstein und lokaler main-Commit-Schutz
status: Done
assignee: []
created_date: '2026-12-28T12:08:26Z'
updated_date: '2026-12-28T12:19:18Z'
field_updated_at:
  status: '2026-12-28T12:19:18.310Z'
  content: '2026-12-28T12:19:18.310Z'
labels:
  - workflow
  - hooks
dependencies: []
ordinal: 208000
workflow_history:
  - at: '2026-12-28T12:08:26Z'
    status: To Do
  - at: '2026-12-28T12:08:30Z'
    from: To Do
    status: In Progress
  - at: '2026-12-28T12:19:18Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4, 5]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ticket E2-2026-12-28-SYNC-REGEL: Lokaler main wird regelmaessig mit origin/main synchronisiert, spaetestens zum Abschluss eines Epics/Meilensteins. Vor dem Start eines neuen Meilensteins muessen git fetch origin und git rev-list --left-right --count origin/main...main 0 0 liefern; sonst zuerst ausstehende Commits ueber Branch und PR nach origin/main bringen und main per --ff-only nachziehen. Push ist Teil des normalen Workflows (Freigabe-Regel gestrichen). Direkte Commits auf main blockiert ein neuer pre-commit-Hook; Merge-Commits aus git merge bleiben erlaubt. Direkte Pushes auf main bleiben ueber Branch-Protection und pre-push-Hook verboten.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 AGENTS.md und docs/workflow.md beschreiben die Sync-Regel mit 0/0-Pruefpunkt vor neuen Meilensteinen und Push als normalen Workflow ohne Freigabevorbehalt
- [x] #2 AGENTS.md und docs/workflow.md nennen den lokalen main-Commit-Schutz und dass Merge-Commits aus git merge erlaubt bleiben
- [x] #3 Neuer pre-commit-Hook lehnt direkte Commits auf main ab erlaubt Merge-Commits ueber MERGE_HEAD und laesst Feature-Branches unberuehrt
- [x] #4 Bats-Tests decken main-Ablehnung Feature-Branch-Erlaubnis und Merge-Commit-Erlaubnis ab
- [x] #5 CHANGELOG.md ist aktualisiert und alle Projekt-Gates sind gruen
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Bats-Tests (RED) fuer den pre-commit-Hook main-Schutz: direkter Commit auf main abgelehnt, Feature-Branch erlaubt, Merge-Commit mit MERGE_HEAD erlaubt; Ende-zu-Ende mit installiertem Hook. 2. Hook .githooks/hooks/pre-commit/020-protect-main implementieren (ausfuehrbar, Header, shellcheck). 3. AGENTS.md, docs/workflow.md und CHANGELOG.md auf Sync-Regel, Push als normalen Workflow und main-Commit-Schutz umstellen. 4. Alle Gates im Worktree. 5. Commit, PR, Merge und lokalen main per --ff-only nachziehen.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umgesetzt in Commits d453a28 (Task), b24c80e (RED-Tests, prover), a4e9303 (Hook 020-protect-main, warden), 7c24f65 (docs/workflow + CHANGELOG, governance), 3276adb (AGENTS.md, orchestrator). Gates im Worktree gruen: pytest 708 passed, bats 28/28 + 16/16, ruff check/format, pyright 0, shellcheck 0, taplo, yamllint, doctor gesund.
<!-- SECTION:NOTES:END -->
