---
id: TASK-27.6.8
title: SPA-Anmeldung und CSRF
status: In Progress
assignee: []
created_date: '2026-12-16 00:55'
updated_date: '2026-12-16 00:55'
labels: []
dependencies: []
parent_task_id: TASK-27.6
ordinal: 67000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Die WebUI (statisches HTML/JS) bekommt eine Anmeldeoberflaeche: beim Laden GET /api/session, bei 401 das Login-Formular, nach Erfolg Nutzer/Rolle anzeigen und Rechner freischalten. Zustandsandernde Aufrufe senden X-CSRF-Token aus dem calc_csrf-Cookie; 401 fuehrt zurueck zum Login; ein Logout-Button beendet die Session. Die Historie zeigt nur noch die eigenen/rollenabhaengigen Eintraege.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ohne Session sieht man nur das Login-Formular; nach Login ist der Rechner nutzbar; POST /api/calculate traegt X-CSRF-Token; 401 fuehrt zum Login zurueck; Logout beendet die Session.
<!-- AC:END -->
