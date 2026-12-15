---
id: TASK-27.6.4
title: 'Browser-API-Schutz: Session, CSRF und per-User-Historie'
status: In Progress
assignee: []
created_date: '2026-12-15 21:09'
updated_date: '2026-12-15 21:09'
labels: []
dependencies: []
parent_task_id: TASK-27.6
ordinal: 61000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Schuetzt die Browser-API: /api/calculate mit Session und CSRF, /api/history nach Rollen-Leseregeln (user: neueste 10 eigene; admin: Union neueste 10 je Nutzer, max 30), neuer Endpunkt /api/results/{id} mit einheitlicher 404 fuer fremd/unbekannt/fremden timeout. Owner kommt ausschliesslich aus der Session.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Zustandsändernde Browser-Requests ohne gueltiges CSRF-Token ergeben 403; ohne Session 401. /api/history liefert die Rollen-Leseregeln. /api/results/{id} liefert fremde, unbekannte oder fremde timeout-Eintraege einheitlich als 404.
<!-- AC:END -->
