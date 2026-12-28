---
id: TASK-48
title: 'Abgleich _tpl_Project: Doku-Dateien und Vorlagen nachziehen'
status: To Do
assignee: []
created_date: '2026-12-28T12:22:44Z'
labels: []
dependencies: []
priority: high
type: docs
ordinal: 209000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Abgleich mit _tpl_Project (Stand 2026-12-28). Fehlende Doku-Dateien: docs/agents.md, docs/best-practices-code-dokumentation.md, docs/communication.md, docs/lsp.md, docs/post-finish.md, docs/project-start.md, docs/robotframework-atdd.md, docs/skills-review.md, docs/SPECS.md, docs/suggested_skills.md, docs/testing.md, docs/threat-model.md, docs/tools.md. docs/templates fehlt komplett (alle 21 Vorlagen des Templates: adr, analyse, backlog-config.yml, bug, decision, epic, feature, frage, meilensteine, meilenstein, pdr, planung, refactor, release, review, spec-delta, spec, spike, story, task, votum). Vorlagen uebernehmen und an Python anpassen, in docs/index.md verlinken.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Fehlende Doku-Dateien aus dem Template uebernommen oder begruendet ausgelassen
- [ ] #2 docs/templates mit den Template-Vorlagen angelegt und an Python angepasst
- [ ] #3 docs/index.md verlinkt alle neuen Dateien; relative Links und Anker gueltig
- [ ] #4 Doku-Gates gruen, CHANGELOG nachgezogen, Aenderung ueber Branch und PR
<!-- AC:END -->
