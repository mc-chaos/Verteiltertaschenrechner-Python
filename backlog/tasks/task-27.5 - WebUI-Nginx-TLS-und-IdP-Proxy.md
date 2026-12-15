---
id: TASK-27.5
title: 'WebUI/Nginx: TLS und IdP-Proxy'
status: To Do
assignee: []
created_date: '2026-12-15 18:09'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 42000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
nginx terminiert TLS, proxyt die IdP-Pfade und sperrt Admin-Pfade.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Extern laeuft der Stack ueber HTTPS; /auth/ wird an Rauthy geproxyt.
- [ ] #2 Rauthy-Admin-Pfade sind von aussen nicht erreichbar.
<!-- AC:END -->
