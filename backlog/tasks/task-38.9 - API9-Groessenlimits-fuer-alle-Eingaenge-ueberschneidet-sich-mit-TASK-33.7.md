---
id: TASK-38.9
title: 'API9: Groessenlimits fuer alle Eingaenge (ueberschneidet sich mit TASK-33.7)'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 03:21'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 156000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Backend liest vollstaendig vor dem 64-KiB-Check, calcops unbegrenzt, Token-Endpunkte unbegrenzt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Alle Eingaenge nutzen ein Streaming-Limit
- [ ] #2 Content-Length wird vorab geprueft
<!-- AC:END -->
