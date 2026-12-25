---
id: TASK-36.3
title: 'OB3: stub_status-Wurzel-Spans abschalten'
status: Done
assignee: []
created_date: '2026-12-18 19:38'
updated_date: '2026-12-19 02:52'
labels:
  - observability
dependencies: []
parent_task_id: TASK-36
ordinal: 136000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Der zweite Listener hat kein otel_trace off - jeder Scrape erzeugt einen Wurzel-Span und haelt accepted_spans trivial positiv.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der stub_status-Listener ist ungetraced
- [ ] #2 Die E2E-Bedingung laesst sich nicht mehr allein durch Scrapes erfuellen
<!-- AC:END -->
