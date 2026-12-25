---
id: TASK-32.6
title: 'A6: E2E-Test fuer den einzigen exponierten Port'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-19 05:55'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 99000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: PROJECT.md behauptet, die E2E-Suite pruefe den einzigen exponierten Port - der Test existiert nicht.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ein Test erwartet, dass interne Ports am Host nicht erreichbar sind
- [ ] #2 Ein versehentlich veroeffentlichter Port laesst den Test scheitern
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
E2E live gruen (10/10): nur der WebUI-Host-Port ist erreichbar, interne Ports inkl. 4317 nicht.
<!-- SECTION:NOTES:END -->
