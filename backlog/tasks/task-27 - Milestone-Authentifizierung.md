---
id: TASK-27
title: '[Milestone] Authentifizierung'
status: In Progress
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
- [ ] #1 Die Auth-Spezifikation ist dokumentiert und mit Rust und Java abgeglichen.
- [ ] #2 Alle Unter-Tasks sind Done.
- [ ] #3 Unit-, Integrations- und E2E-Tests sind gruen.
- [ ] #4 Dokumentation inklusive ADR, PDR und Nachweisen ist vollstaendig.
<!-- AC:END -->
