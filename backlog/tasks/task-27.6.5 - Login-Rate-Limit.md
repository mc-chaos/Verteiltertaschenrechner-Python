---
id: TASK-27.6.5
title: Login-Rate-Limit
status: In Progress
assignee: []
created_date: '2026-12-15 22:00'
updated_date: '2026-12-15 22:00'
labels: []
dependencies: []
parent_task_id: TASK-27.6
ordinal: 64000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Begrenzt Login-Versuche pro Client-Adresse und Nutzername mit festem Fenster: ueber dem Limit 429 mit Retry-After, erfolgreicher Login setzt den Zaehler zurueck. Limiter ist injizierbar und mit Fake-Uhr testbar.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ueber dem Limit antwortet POST /api/login mit 429 und Retry-After; nach Ablauf des Fensters oder nach erfolgreichem Login ist ein neuer Versuch moeglich.
<!-- AC:END -->
