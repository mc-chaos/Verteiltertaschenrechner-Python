---
id: TASK-38.10
title: 'API10: SOAP Content-Type und SOAPAction pruefen oder Lenienz dokumentieren'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 01:44'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 157000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Der SOAP-Endpunkt parst jeden Body unabhaengig von Headern.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Nicht-XML wird mit 415 oder Client-Fault abgelehnt oder die Lenienz ist begruendet
- [ ] #2 Ein Test deckt den Fall ab
<!-- AC:END -->
