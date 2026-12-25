---
id: TASK-35.3
title: 'F3: Secure-Cookie unabhaengig von request.url.scheme setzen'
status: Done
assignee: []
created_date: '2026-12-18 19:17'
updated_date: '2026-12-18 19:55'
labels:
  - sicherheit
  - threat-model
dependencies: []
parent_task_id: TASK-35
ordinal: 80000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Das Secure-Attribut haengt an request.url.scheme; Nginx setzt kein X-Forwarded-Proto - auch nach TLS-Terminierung bliebe das Cookie ohne Secure.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Secure wird ueber vertrauenswuerdiges Forwarded-Proto oder Deployment-Flag gesteuert
- [ ] #2 Ohne TLS bleibt das Verhalten lokal nutzbar
- [ ] #3 Tests decken beide Faelle ab
<!-- AC:END -->
