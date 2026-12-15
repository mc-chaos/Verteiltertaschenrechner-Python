---
id: TASK-27.7
title: 'Backend: Bearer-Validierung im SOAP-Endpunkt'
status: In Progress
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-15 19:36'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 44000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Backend validiert Bearer-Tokens (iss, exp, aud, typ) und antwortet korrekt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ungueltige oder fehlende Tokens ergeben 401 mit WWW-Authenticate; gueltige Identitaet ohne Recht 403.
<!-- AC:END -->
