---
id: TASK-35.2
title: 'F2: Login-Rate-Limit pro Client oder global dokumentieren'
status: To Do
assignee: []
created_date: '2026-12-18 19:17'
updated_date: '2026-12-18 19:55'
labels:
  - sicherheit
  - threat-model
dependencies: []
parent_task_id: TASK-35
ordinal: 79000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig-Mittel: Der Limit-Key nutzt die Adresse des Nginx-Containers - faktisch ein globaler Bucket pro Benutzername statt je Client. Der Limiter-Speicher ist unbegrenzt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Council-Entscheidung ist umgesetzt oder das globale Limit ausdruecklich dokumentiert
- [ ] #2 Der Limiter-Speicher ist begrenzt oder wird bereinigt
- [ ] #3 Gezielte Konto-Sperre durch fremde Versuche ist verhindert oder bewertet
- [ ] #4 Tests decken das Verhalten ab
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Doku auf global-pro-Benutzername korrigiert (9514aa3) und Limiter-Speicher auf 4096 Schluessel begrenzt. Exponentieller kontobasierter Backoff noch offen.
<!-- SECTION:NOTES:END -->
