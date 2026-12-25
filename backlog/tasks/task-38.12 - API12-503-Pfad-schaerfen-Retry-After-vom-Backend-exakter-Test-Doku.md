---
id: TASK-38.12
title: 'API12: 503-Pfad schaerfen (Retry-After vom Backend, exakter Test, Doku)'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 01:30'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 159000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Das Backend sendet kein Retry-After, das Frontend erfindet 5 s; architecture.md, ADR-002 und Test-Docstrings sind veraltet.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Das Backend setzt Retry-After
- [ ] #2 Der Test prueft den exakten Wert und den Fehlertyp
- [ ] #3 Doku und Docstrings sind aktualisiert
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Backend sendet Retry-After: 5; Frontend uebernimmt den Wert (Fallback 5 s). Doku und ADR-002 nachgezogen. Test-Docstrings bereits aktuell.
<!-- SECTION:NOTES:END -->
