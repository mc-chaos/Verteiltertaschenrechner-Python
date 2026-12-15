---
id: TASK-23
title: 'Oeffentliches GitHub-Repository: Workflow und Dokumentation aktualisieren'
status: In Progress
assignee: []
created_date: '2026-12-15 14:51'
updated_date: '2026-12-15 14:51'
labels: []
dependencies: []
ordinal: 33000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Das Projekt wird als oeffentliches GitHub-Repository unter https://github.com/mc-chaos/Verteiltertaschenrechner-Python veroeffentlicht. Die Integration bleibt lokal; nur main wird veroeffentlicht. Dokumentation, Projektregeln und der lokale Workflow werden an das oeffentliche Remote angepasst.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 docs/workflow.md beschreibt das oeffentliche Remote, die weiterhin lokale Integration und den bewussten Veroeffentlichungs-Push
- [ ] #2 AGENTS.md nennt den lokalen Integrations-Workflow und das oeffentliche Veroeffentlichungs-Remote statt eines rein lokalen Workflows
- [ ] #3 docs/PROJECT.md fuehrt das GitHub-Remote nicht mehr als Anti-Ziel, sondern verweist auf ADR-007
- [ ] #4 Ein ADR-007 dokumentiert Entscheidung, Folgen und die abgeloesten Anti-Ziele der Spezifikation
- [ ] #5 README.md verlinkt das oeffentliche Repository
- [ ] #6 CHANGELOG.md enthaelt einen Eintrag unter Unreleased
- [ ] #7 Alle Qualitaetsschranken sind gruen und docs/superpowers/ ist unveraendert
<!-- AC:END -->
