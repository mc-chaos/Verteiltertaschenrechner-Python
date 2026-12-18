---
id: TASK-38.1
title: 'API1: /auth/jwks als intern dokumentieren oder proxien'
status: To Do
assignee: []
created_date: '2026-12-18 19:41'
labels:
  - api
dependencies: []
parent_task_id: TASK-38
ordinal: 148000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: auth.md nennt GET /auth/jwks als Browser-Endpunkt, nginx proxyt aber nur /api/ und /otel/v1/* - am Browser 404.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die Doku beschreibt den Endpunkt als intern oder er ist ueber nginx erreichbar
- [ ] #2 README und auth.md stimmen mit nginx.conf ueberein
<!-- AC:END -->
