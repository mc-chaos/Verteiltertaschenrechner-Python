---
id: TASK-43
title: WebUI auf Port 8110
status: Done
assignee: []
created_date: '2026-12-21 20:29'
updated_date: '2026-12-21 20:38'
labels:
  - direktive-2026-12-21
milestone: m-1
dependencies: []
type: chore
ordinal: 204000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Umsetzung der Direktive 2026-12-21 (Bus-Dokument `docs/24978c5ea6c632b1-direktive-2026-12-21-mensch.md`): Einheitlicher WebUI-Port 8110.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 WEBUI_PORT Default 8110
- [ ] #2 Skripte/Doku/Tests angepasst
- [ ] #3 Nur Loopback-Bind
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
WEBUI_HOST_PORT Default 8110 in Compose, Skripten und Env-Template; nginx intern 8080; 721 Unit-Tests und Bats gruen. Hinweis: lokale config/local-secrets.conf kann WEBUI_PORT noch auf 8080 setzen.
<!-- SECTION:NOTES:END -->
