---
id: TASK-27.9.2
title: 'OTLP-Collector: OIDC-Pruefung der dienst-internen Tokens'
status: In Progress
assignee: []
created_date: '2026-12-15 21:21'
updated_date: '2026-12-16 05:35'
labels: []
dependencies: []
parent_task_id: TASK-27.9
ordinal: 63000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Spaetere Ausbaustufe laut Spezifikation Abschnitt 11: Collector prueft JWKS, iss, aud und typ. Voraussetzung: alle OTLP-Sender (Frontend, Backend, calcops, otel-tui-Pfade) tragen gueltige Tokens.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Collector verwirft ungueltige oder fremde Tokens still und akzeptiert gueltige.
<!-- AC:END -->
