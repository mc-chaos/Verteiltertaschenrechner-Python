---
id: TASK-32.2
title: 'A1: Ressourcenlimits im Compose-Stack ergaenzen'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-19 02:30'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 95000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Kein Dienst hat mem_limit, cpus oder pids_limit - ein defekter Container kann den Host unbegrenzt belasten.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Mindestens db, mq, Collector, frontend, backend und calcops haben Limits
- [ ] #2 Oder der bewusste Verzicht ist in docs/architecture.md begruendet
<!-- AC:END -->
