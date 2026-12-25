---
id: TASK-35.6
title: 'F6: Login-Timing bei unbekanntem Benutzer angleichen'
status: Done
assignee: []
created_date: '2026-12-18 19:17'
updated_date: '2026-12-19 00:12'
labels:
  - sicherheit
  - threat-model
dependencies: []
parent_task_id: TASK-35
ordinal: 83000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Die Passwortverifikation laeuft nur bei existierendem Nutzer - Timing erlaubt Benutzernamen-Enumeration trotz einheitlicher 401-Antwort.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Unbekannte Nutzer durchlaufen eine konstante Verifikation gegen einen Dummy-Hash
- [ ] #2 Ein Test belegt keine signifikante Laufzeitdifferenz
<!-- AC:END -->
