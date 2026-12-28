---
id: TASK-48
title: 'Abgleich _tpl_Project: Doku-Dateien und Vorlagen nachziehen'
status: Done
assignee: []
created_date: '2026-12-28T12:22:44Z'
updated_date: '2026-12-28T12:49:41Z'
field_updated_at:
  status: '2026-12-28T12:49:41.274Z'
  content: '2026-12-28T12:49:41.274Z'
labels: []
dependencies: []
priority: high
type: docs
ordinal: 209000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
  - at: '2026-12-28T12:39:33Z'
    from: To Do
    status: In Progress
  - at: '2026-12-28T12:49:41Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Abgleich mit _tpl_Project (Stand 2026-12-28). Fehlende Doku-Dateien: docs/agents.md, docs/best-practices-code-dokumentation.md, docs/communication.md, docs/lsp.md, docs/post-finish.md, docs/project-start.md, docs/robotframework-atdd.md, docs/skills-review.md, docs/SPECS.md, docs/suggested_skills.md, docs/testing.md, docs/threat-model.md, docs/tools.md. docs/templates fehlt komplett (alle 21 Vorlagen des Templates: adr, analyse, backlog-config.yml, bug, decision, epic, feature, frage, meilensteine, meilenstein, pdr, planung, refactor, release, review, spec-delta, spec, spike, story, task, votum). Vorlagen uebernehmen und an Python anpassen, in docs/index.md verlinken.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Fehlende Doku-Dateien aus dem Template uebernommen oder begruendet ausgelassen
- [x] #2 docs/templates mit den Template-Vorlagen angelegt und an Python angepasst
- [x] #3 docs/index.md verlinkt alle neuen Dateien; relative Links und Anker gueltig
- [x] #4 Doku-Gates gruen, CHANGELOG nachgezogen, Aenderung ueber Branch und PR
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Template-Doku (12 fehlende Dateien; skills-review.md liefert TASK-50) und docs/templates (21 Vorlagen) aus _tpl_Project uebernehmen und an Python/Podman anpassen. 2. docs/index.md um alle neuen Dateien und Vorlagen ergaenzen, relative Links/Anker pruefen. 3. CHANGELOG nachziehen, Doku-Gates pruefen. 4. Commit, Branch, PR, Merge, main nachziehen.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umgesetzt: 8297bb6 (Task-Uebernahme TASK-48..51), bea5dad (12 fehlende Doku-Dateien + 21 Vorlagen unter docs/templates, docs/index.md, CHANGELOG; Role governance), zusaetzlicher Linkfix in ADR-002 (Role governance). docs/skills-review.md bewusst TASK-50 zugeordnet. Doku-Gates: check-docs.sh --strict gruen, yamllint gruen. PR folgt.
<!-- SECTION:NOTES:END -->
