---
id: TASK-49
title: 'Abgleich _tpl_Project: Skripte, Hooks und GitHub-Dateien angleichen'
status: In Progress
assignee: []
created_date: '2026-12-28T12:22:44Z'
updated_date: '2026-12-28T12:53:23Z'
field_updated_at:
  content: '2026-12-28T12:53:23.254Z'
  status: '2026-12-28T12:53:23.254Z'
labels: []
dependencies: []
priority: high
type: chore
ordinal: 210000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
  - at: '2026-12-28T12:53:23Z'
    from: To Do
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Abgleich mit _tpl_Project (Stand 2026-12-28). Fehlende Skripte: scripts/backlog-hygiene.sh, scripts/check-docs.sh, scripts/normalize-markdown.sh, scripts/skills-review-check.sh. Abweichende Skripte: scripts/doctor.sh, scripts/clean-tmp.sh, scripts/backlog.sh. Hooks vorhanden: commit-msg/010-conventional-commits, commit-msg/060-role-write-scope, pre-commit/010-quality-checks, pre-commit/020-protect-main (aus TASK-47; entspricht dem Template-Hook 090-main-commit-guard, andere Nummer und Name), pre-push/010-prevent-main-push. Es fehlen: pre-commit/020-hygiene, 030-secret-scan, 040-typos, 050-markdown-links, 070-project-start, 080-backlog-worktree, pre-push/020-tag-version-consistency, 040-conventional-commits-range sowie post-checkout/post-merge; 010-quality-checks entspricht 010-lint-and-format des Templates. Fehlende Dateien: .github/copilot-instructions.md, .github/PULL_REQUEST_TEMPLATE.md, .cursorrules, .markdownlint.yaml, .megalinter.yaml, SECURITY.md.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Fehlende Skripte uebernommen oder projektspezifisch begruendet ausgelassen
- [ ] #2 Hooks auf Template-Stand gebracht (Zuschnitt auf Python/Podman, 090 mit TASK-47 abgestimmt)
- [ ] #3 Fehlende GitHub-/Tool-Dateien (.github, .markdownlint.yaml, .megalinter.yaml, .cursorrules, SECURITY.md) ergaenzt
- [ ] #4 Hook-Tabelle, docs/quality.md und CHANGELOG aktualisiert, Gates gruen
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. RED-Tests: pre-commit-main-guard.bats (090), autohook.bats, 020-protect-main-Tests ersetzen, pre-push-Test auf Branch-Muster anpassen. 2. Hooks/Skripte: pre-commit 020-hygiene, 030-secret-scan, 040-typos, 050-markdown-links, 070-project-start, 080-backlog-worktree, 090-main-commit-guard (statt 020-protect-main), pre-push 010 Branch-Muster, 020-tag-version-consistency, 030-uv-lock-check, 040-conventional-commits-range, post-checkout/post-merge, autohook, backlog-hygiene/check-docs/normalize-markdown/project-start-checks, backlog.sh, doctor.sh (Template + Python-Anteile), .gitignore. 3. GitHub-/Tool-Dateien (.github/copilot-instructions.md, PULL_REQUEST_TEMPLATE.md, .cursorrules, .markdownlint.yaml, .megalinter.yaml, SECURITY.md). 4. docs/projekt-start (13 Marker + milestone-m1-Waiver), docs/quality, docs/workflow, docs/task-management, CHANGELOG; Hooks installieren. 5. Gates im Worktree. 6. Commit, PR, Merge, main nachziehen; TASK-49-Abschluss ueber backlog/<datum>-Branch.
<!-- SECTION:PLAN:END -->
