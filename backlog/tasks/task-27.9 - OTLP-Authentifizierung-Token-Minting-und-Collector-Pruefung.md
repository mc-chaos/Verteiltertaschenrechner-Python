---
id: TASK-27.9
title: 'OTLP-Authentifizierung: Token-Minting und Collector-Pruefung'
status: In Progress
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-15 21:22'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 46000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Kurzlebige OTLP-Tokens ueber das Frontend ausgeben; Collector prueft Audience und Token-Typ.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Collector verwirft ungueltige oder fremde Tokens still und akzeptiert gueltige.
- [ ] #2 Rate-Limit fuer das Minting ist aktiv.
<!-- AC:END -->
