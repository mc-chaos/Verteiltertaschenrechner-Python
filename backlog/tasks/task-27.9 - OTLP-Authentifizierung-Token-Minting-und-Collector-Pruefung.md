---
id: TASK-27.9
title: 'OTLP-Authentifizierung: Token-Minting und Collector-Pruefung'
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-17 20:04'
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
- [x] #1 Collector verwirft ungueltige oder fremde Tokens still und akzeptiert gueltige.
- [x] #2 Rate-Limit fuer das Minting ist aktiv.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Abschluss (Backlog-Lane): Alle Subtasks Done (27.9.1, 27.9.2). AC 1 belegt durch 27.9.2/Stack-Verifikation (Collector OIDC: ohne Bearer 401, mit gültigem Token 200). AC 2 laut abgeschlossenem Subtask 27.9.1 (Rate-Limit Minting) umgesetzt.
<!-- SECTION:NOTES:END -->
