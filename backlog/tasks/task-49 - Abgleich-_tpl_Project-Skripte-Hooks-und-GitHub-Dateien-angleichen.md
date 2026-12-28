---
id: TASK-49
title: 'Abgleich _tpl_Project: Skripte, Hooks und GitHub-Dateien angleichen'
status: To Do
assignee: []
created_date: '2026-12-28T12:22:44Z'
updated_date: '2026-12-28T12:26:36Z'
field_updated_at:
  content: '2026-12-28T12:26:36.887Z'
labels: []
dependencies: []
priority: high
type: chore
ordinal: 210000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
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
