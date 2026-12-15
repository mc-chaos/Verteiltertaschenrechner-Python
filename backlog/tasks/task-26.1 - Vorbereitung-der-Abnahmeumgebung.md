---
id: TASK-26.1
title: Vorbereitung der Abnahmeumgebung
status: To Do
assignee: []
created_date: '2026-12-15 18:06'
labels: []
dependencies: []
parent_task_id: TASK-26
ordinal: 37000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Umgebung, Konfiguration und Stack fuer die Abnahme herstellen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 scripts/doctor.sh endet mit Exit-Code 0 und die Python-Umgebung ist synchron (Python 3.12).
- [ ] #2 config/local-secrets.conf ist vollstaendig, ohne Platzhalter und mit Modus 600.
- [ ] #3 Der Stack laeuft, die WebUI ist unter http://localhost:8080 erreichbar und oteltui ist verbunden.
<!-- AC:END -->
