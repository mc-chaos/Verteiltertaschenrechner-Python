---
id: TASK-33.4
title: 'S5: Container-Haertung nachziehen (mq, db, Collector, Image-Digests)'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 02:52'
labels:
  - sicherheit
  - container
dependencies: []
parent_task_id: TASK-33
ordinal: 88000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: mq laeuft als root ohne cap_drop, db ohne cap_drop, der Collector ohne tmpfs und Healthcheck; alle Images sind per Tag statt Digest gepinnt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 mq laeuft non-root mit cap_drop ALL
- [ ] #2 db hat cap_drop
- [ ] #3 Der Collector hat einen Healthcheck auf 13133 und tmpfs
- [ ] #4 Images sind per Digest gepinnt
<!-- AC:END -->
