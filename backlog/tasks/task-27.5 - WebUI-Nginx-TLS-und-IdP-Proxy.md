---
id: TASK-27.5
title: 'WebUI/Nginx: TLS und IdP-Proxy'
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-17 20:05'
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

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Bewusste Phase-1-Abweichung (ADR-009): Kein TLS-Zwang/HTTPS-Termination und kein Rauthy-/auth-Proxy im lokalen Stack umgesetzt. Lokaler Betrieb bleibt HTTP (Loopback), Auth lokal im Frontend-BFF; TLS/Rauthy-Proxy als spätere Migration vorgesehen. AC 1/2 nicht zutreffend/nicht abgehakt.
<!-- SECTION:NOTES:END -->
