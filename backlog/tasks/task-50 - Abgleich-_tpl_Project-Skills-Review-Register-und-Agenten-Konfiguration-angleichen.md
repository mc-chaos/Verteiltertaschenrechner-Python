---
id: TASK-50
title: >-
  Abgleich _tpl_Project: Skills, Review-Register und Agenten-Konfiguration
  angleichen
status: To Do
assignee: []
created_date: '2026-12-28T12:22:44Z'
labels: []
dependencies: []
priority: high
type: chore
ordinal: 211000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
In .agents/skills sind 15 Skills vorhanden: 14 Python-/SQL-Zusatzskills und secrets-management. 73 der 74 Template-Skills fehlen, u. a. agent-bus, ponytail, caveman, judge, documentation-writer, project-manager-backlog, verification-planning, bash-linux, bash-scripting, bash-defensive-patterns, breakdown-*, create-architectural-decision-record, create-implementation-plan, ci-cd-security, codeql, dependabot, editorconfig, github-actions-hardening, multi-stage-dockerfile, prd, repo-standardizer, secret-scanning, security-review, structured-autonomy-*, test-gap-audit, threat-model-analyst. skills-lock.json hat 5047 Bytes (Template 27799). docs/skills-review.md und scripts/skills-review-check.sh fehlen. Kein CLAUDE.md, kein .opencode/plugins/bus-watcher (Template und andere Projekte haben beides). Native Agenten: 5 (judge, orchestrator, prover, smith, warden); chronicler/documenter fehlen in opencode.jsonc und in den Top-Level-Agents der Slim-Konfiguration. Vorhanden: .claude/skills. Hinweis: Permission-Aenderungen vor Umsetzung dem Menschen zur Freigabe vorlegen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Fehlende Template-Skills geprueft und uebernommen oder projektspezifisch begruendet ausgelassen
- [ ] #2 skills-lock.json aktualisiert; Hash-Werte stimmen
- [ ] #3 docs/skills-review.md als Review-Register angelegt und mit scripts/skills-review-check.sh geprueft
- [ ] #4 CLAUDE.md und .opencode/plugins/bus-watcher ergaenzt; chronicler/documenter-Konfiguration mit Freigabe des Menschen wiederhergestellt
<!-- AC:END -->
