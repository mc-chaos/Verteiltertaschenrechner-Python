---
id: TASK-35.5
title: 'F5: JWKS-Reload bei unbekanntem kid begrenzen'
status: To Do
assignee: []
created_date: '2026-12-18 19:17'
labels:
  - sicherheit
  - threat-model
dependencies: []
parent_task_id: TASK-35
ordinal: 82000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Ein unbekannter kid loest pro Request einen JWKS-Reload aus - DoS-Amplifikation aus dem core_net moeglich.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Unbekannte kids loesen hoechstens einen begrenzten Reload aus
- [ ] #2 Ein Negativ-Cache oder Rate-Limit ist implementiert
- [ ] #3 Tests decken wiederholte unbekannte kids ab
<!-- AC:END -->
