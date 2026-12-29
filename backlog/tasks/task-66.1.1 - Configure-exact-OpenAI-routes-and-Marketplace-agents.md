---
id: TASK-66.1.1
title: Configure exact OpenAI routes and Marketplace agents
status: To Do
assignee:
  - '@warden'
created_date: '2026-12-29T21:44:05Z'
updated_date: '2026-12-29T21:44:22Z'
field_updated_at:
  content: '2026-12-29T21:44:22.555Z'
labels: []
milestone: m-2
dependencies:
  - TASK-68.2.1
references:
  - .opencode/oh-my-opencode-slim.json
decisions:
  - decision-1
parent_task_id: TASK-66.1
type: feature
ordinal: 237000
workflow_history:
  - at: '2026-12-29T21:44:05Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Konfiguriere genau 16 openai/-Routen in .opencode/oh-my-opencode-slim.json. Terra=openai/gpt-6.1-terra; luna=openai/gpt-6-luna. Matrix: orchestrator terra-medium → luna-medium; oracle terra-high → luna-high; explorer luna-low → terra-low; designer luna-medium → terra-medium; observer luna-high ohne Fallback; fixer terra-low → luna-high; smith, prover, warden, paladin, judge und skeptic jeweils terra-high → luna-high; validator luna-low → terra-low; documenter und chronicler jeweils luna-medium → terra-medium; fast-generic luna-low → terra-low. Varianten exakt wie genannt. Exakt sechs Marketplace-Adds: alvin/paladin, alvin/documenter, alvin/validator, mhenke/skeptic, alvin/fast-generic, capybearista/chronicler. Keine Änderungen an disabled_agents, native Permissions, Host-Grants, Hooks, anderen Presets oder nicht genehmigten Feldern. Getrennter Governance-PR mit ausschließlich CHANGELOG.md und minimalem [Unreleased]-Eintrag basiert auf aktuellem main und wird vor dem separaten Config-PR gemergt; kein gemeinsamer oder gestapelter PR. Keine Behauptung über erfolgte Live-Inferenz oder deren Verhalten.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Exakt 16 OpenAI-Routen mit den festgelegten Modellen und Varianten sind konfiguriert.
- [ ] #2 Exakt die sechs genehmigten Marketplace-Adds sind enthalten.
- [ ] #3 observer verwendet luna-high ohne Fallback.
- [ ] #4 disabled_agents, native Permissions, Host-Grants, Hooks, andere Presets und nicht genehmigte Felder sind unverändert.
- [ ] #5 JSON- und Doctor-Gates sind mit Exit-0-Nachweisen belegt.
- [ ] #6 Der separate Config-PR wird erst nach Merge des getrennten Changelog-PRs erstellt/eingereicht.
<!-- AC:END -->
