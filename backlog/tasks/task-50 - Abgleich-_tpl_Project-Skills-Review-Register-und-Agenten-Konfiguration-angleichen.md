---
id: TASK-50
title: >-
  Abgleich _tpl_Project: Skills, Review-Register und Agenten-Konfiguration
  angleichen
status: Done
assignee: []
created_date: '2026-12-28T12:22:44Z'
updated_date: '2026-12-28T13:35:38Z'
field_updated_at:
  status: '2026-12-28T13:35:38.885Z'
  content: '2026-12-28T13:35:38.885Z'
labels: []
dependencies: []
priority: high
type: chore
ordinal: 211000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
  - at: '2026-12-28T13:07:17Z'
    from: To Do
    status: In Progress
  - at: '2026-12-28T13:35:38Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In .agents/skills sind 15 Skills vorhanden: 14 Python-/SQL-Zusatzskills und secrets-management. 73 der 74 Template-Skills fehlen, u. a. agent-bus, ponytail, caveman, judge, documentation-writer, project-manager-backlog, verification-planning, bash-linux, bash-scripting, bash-defensive-patterns, breakdown-*, create-architectural-decision-record, create-implementation-plan, ci-cd-security, codeql, dependabot, editorconfig, github-actions-hardening, multi-stage-dockerfile, prd, repo-standardizer, secret-scanning, security-review, structured-autonomy-*, test-gap-audit, threat-model-analyst. skills-lock.json hat 5047 Bytes (Template 27799). docs/skills-review.md und scripts/skills-review-check.sh fehlen. Kein CLAUDE.md, kein .opencode/plugins/bus-watcher (Template und andere Projekte haben beides). Native Agenten: 5 (judge, orchestrator, prover, smith, warden); chronicler/documenter fehlen in opencode.jsonc und in den Top-Level-Agents der Slim-Konfiguration. Vorhanden: .claude/skills. Hinweis: Permission-Aenderungen vor Umsetzung dem Menschen zur Freigabe vorlegen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Fehlende Template-Skills geprueft und uebernommen oder projektspezifisch begruendet ausgelassen
- [x] #2 skills-lock.json aktualisiert; Hash-Werte stimmen
- [x] #3 docs/skills-review.md als Review-Register angelegt und mit scripts/skills-review-check.sh geprueft
- [x] #4 CLAUDE.md und .opencode/plugins/bus-watcher ergaenzt; chronicler/documenter-Konfiguration mit Freigabe des Menschen wiederhergestellt
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. 73 fehlende Template-Skills uebernehmen (inkl. LICENSE bei secrets-management), 14 Zusatzskills behalten; skills-lock.json mergen; docs/skills-review.md mit scripts/skills-review-check.sh anlegen und pruefen. 2. CLAUDE.md und .opencode/plugins/bus-watcher ergaenzen (.gitignore-Ausnahme, node logic.test.mjs). 3. Freigegebene chronicler/documenter-Konfiguration in opencode.jsonc und .opencode/oh-my-opencode-slim.json wiederherstellen (Reload-Gate beachten). 4. docs/index.md/CHANGELOG nachziehen, Gates im Worktree, Commit, PR/Merge; Abschluss ueber backlog/<datum>-Branch.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umgesetzt in Commits 2317528, 538215c, 7089421, 3753bda; PR #23, Merge 0b41ed3. 88 Skills (74 Template + 14 Projekt), 84 Lock-Eintraege, skills-review-check --strict gruen; bus-watcher-Test ok; chronicler/documenter gemaess Freigabe in opencode.jsonc und .opencode/oh-my-opencode-slim.json (Host-Reload erforderlich; keine Aussage zur Laufzeitverfuegbarkeit vor bestaetigtem Reload). Gates: 12/12 Exit 0 (46 Bats, pytest 708, ruff/format, pyright 0, shellcheck 0, taplo, yamllint, check-docs --strict 576, doctor 58 ok/0 Fehler).
<!-- SECTION:NOTES:END -->
