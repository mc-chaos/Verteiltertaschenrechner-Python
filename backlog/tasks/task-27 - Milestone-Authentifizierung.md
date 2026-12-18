---
id: TASK-27
title: '[Milestone] Authentifizierung'
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-15 18:09'
labels: []
dependencies: []
ordinal: 37000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Multi-User-Authentifizierung fuer den verteilten Taschenrechner nach dem Vorbild der Schwesterprojekte: IdP (Rauthy, OIDC mit PKCE), BFF-Session im Frontend, Token-Exchange zum Backend, Bearer-Validierung in Backend und calcops, OTLP-Authentifizierung, Rollen admin/user und per-User-Historie. Der Meilenstein wird in Phasen umgesetzt; jede Phase ist ein eigener Unter-Task mit Tests.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Die Auth-Spezifikation ist dokumentiert und mit Rust und Java abgeglichen.
- [x] #2 Alle Unter-Tasks sind Done.
- [x] #3 Unit-, Integrations- und E2E-Tests sind gruen.
- [x] #4 Dokumentation inklusive ADR, PDR und Nachweisen ist vollstaendig.
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
- Menschliche Abnahme: Sascha, 2026-12-18: Auth-Meilenstein abgenommen ohne Einschränkungen (siehe TASK-27.12).
<!-- COMMENTS:END -->
