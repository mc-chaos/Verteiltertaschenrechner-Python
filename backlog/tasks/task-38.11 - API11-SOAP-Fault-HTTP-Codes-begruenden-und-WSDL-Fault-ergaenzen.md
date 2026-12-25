---
id: TASK-38.11
title: 'API11: SOAP-Fault-HTTP-Codes begruenden und WSDL-Fault ergaenzen'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 04:11'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 158000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: SOAP 1.1 verlangt HTTP 500 fuer Faults, das Backend nutzt 400/401/403/503; die WSDL deklariert keinen Fault.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Abweichung ist in ADR-002 begruendet
- [ ] #2 Die WSDL deklariert Fault und Fault-Message
<!-- AC:END -->
