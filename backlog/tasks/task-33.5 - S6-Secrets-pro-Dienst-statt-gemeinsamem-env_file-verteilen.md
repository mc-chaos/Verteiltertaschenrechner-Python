---
id: TASK-33.5
title: 'S6: Secrets pro Dienst statt gemeinsamem env_file verteilen'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 04:44'
labels:
  - sicherheit
  - secrets
dependencies: []
parent_task_id: TASK-33
ordinal: 89000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Jeder Dienst sieht alle Secrets (DB, Redis, Seeds, OTLP-Client-Secret), obwohl er nur wenige braucht.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Jeder Dienst erhaelt nur die benoetigten Variablen
- [ ] #2 Der Stack startet unveraendert gruen
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Live verifiziert: Stack up/down Exit 0, Health ok, Secret-Scope je Dienst bestaetigt.
<!-- SECTION:NOTES:END -->
