---
id: TASK-27.4
title: IdP Rauthy im Compose-Stack
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-17 20:04'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 41000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Rauthy als OIDC-IdP in den lokalen Stack aufnehmen, ohne Secrets im Repo.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Rauthy laeuft im Stack und die Repo-Konfiguration enthaelt keine Geheimnisse.
- [ ] #2 Login-Redirect und Callback funktionieren lokal.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Bewusste Phase-1-Abweichung (ADR-009): Kein externer IdP (Rauthy) und kein OIDC-Redirect/Callback im lokalen Stack umgesetzt. Stattdessen lokale Session-Auth im BFF + lokaler Token-Aussteller; OIDC/Rauthy als spätere Migration vorgesehen. AC 1/2 nicht zutreffend/nicht abgehakt, da Rauthy bewusst nicht eingeführt wurde.
<!-- SECTION:NOTES:END -->
