---
id: TASK-38.2
title: 'API2: Backend-Auth-Fehler korrekt abbilden (401/403 statt 422)'
status: Done
assignee: []
created_date: '2026-12-18 19:41'
updated_date: '2026-12-19 04:01'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 149000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Ein abgelehntes Dienst-Token erscheint dem Browser als 422 Eingabefehler - eigene Ausnahme und Abbildung auf 502 oder Durchreichung noetig.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Auth-Faults sind von Client-Faults unterscheidbar
- [ ] #2 Ein Test deckt den 401-Fall ab
- [ ] #3 ADR-002 und Doku sind aktualisiert
<!-- AC:END -->
