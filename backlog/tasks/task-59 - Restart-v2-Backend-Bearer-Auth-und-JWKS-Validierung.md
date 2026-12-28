---
id: TASK-59
title: 'Restart v2: Backend Bearer-Auth und JWKS-Validierung'
status: To Do
assignee: []
created_date: '2026-12-28T16:21:11Z'
labels: []
dependencies:
  - TASK-58
references:
  - docs/superpowers/specs/2026-12-15-auth-multiuser-design.md
  - docs/auth.md
  - docs/security.md
  - docs/adr/ADR-013-grpc-statt-soap.md
priority: high
type: feature
ordinal: 220000
workflow_history:
  - at: '2026-12-28T16:21:11Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Backend-Inkrement 4 (abhaengig von TASK-58). Basis: docs/superpowers/specs/2026-12-15-auth-multiuser-design.md, docs/auth.md, docs/security.md, docs/adr/ADR-013-grpc-statt-soap.md. In einem Worktree/Branch per TDD: Bearer-Auth im gRPC-Backend (Metadata authorization), Token-Pruefung gegen JWKS (AUTH_JWKS_URL Default http://frontend:8000/auth/jwks, AUTH_ISSUER Default http://frontend:8000): aud=backend, typ=at+jwt, iss, exp, Rollen admin|user; fail-closed; einmaliger Reload bei unbekanntem kid; owner_sub/owner_name ausschliesslich aus Token, nie aus Client-Feldern; Fehlercodes UNAUTHENTICATED (Token fehlt/ungueltig, deutsche Meldung z. B. 'Das Bearer-Token fehlt oder ist ungueltig.') und PERMISSION_DENIED (Rolle/Scope); Integration in create_backend_app; injizierbarer HTTP-Abruf fuer Tests. Tests tests/unit/test_auth_validator.py und tests/unit/test_backend_auth.py. Out of scope: Frontend-Token-Aussteller/Login (eigenes Inkrement).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Unit-Tests fuer JWKS-Validierung und gRPC-Auth-Fehlerabbildung an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert Bearer-Auth/JWKS-Validierung und Integration in die Backend-App bis GREEN, ohne Prover-Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->
