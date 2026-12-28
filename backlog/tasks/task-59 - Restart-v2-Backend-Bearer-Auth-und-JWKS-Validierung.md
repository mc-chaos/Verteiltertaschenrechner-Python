---
id: TASK-59
title: 'Restart v2: Backend Bearer-Auth und JWKS-Validierung'
status: Done
assignee: []
created_date: '2026-12-28T16:21:11Z'
updated_date: '2026-12-28T20:07:50Z'
field_updated_at:
  content: '2026-12-28T20:07:50.578Z'
  status: '2026-12-28T20:07:50.578Z'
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
  - at: '2026-12-28T20:07:50Z'
    from: To Do
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Backend-Inkrement 4 (abhaengig von TASK-58). Basis: docs/superpowers/specs/2026-12-15-auth-multiuser-design.md, docs/auth.md, docs/security.md, docs/adr/ADR-013-grpc-statt-soap.md. In einem Worktree/Branch per TDD: Bearer-Auth im gRPC-Backend (Metadata authorization), Token-Pruefung gegen JWKS (AUTH_JWKS_URL Default http://frontend:8000/auth/jwks, AUTH_ISSUER Default http://frontend:8000): aud=backend, typ=at+jwt, iss, exp, Rollen admin|user; fail-closed; einmaliger Reload bei unbekanntem kid; owner_sub/owner_name ausschliesslich aus Token, nie aus Client-Feldern; Fehlercodes UNAUTHENTICATED (Token fehlt/ungueltig, deutsche Meldung z. B. 'Das Bearer-Token fehlt oder ist ungueltig.') und PERMISSION_DENIED (Rolle/Scope); Integration in create_backend_app; injizierbarer HTTP-Abruf fuer Tests. Tests tests/unit/test_auth_validator.py und tests/unit/test_backend_auth.py. Out of scope: Frontend-Token-Aussteller/Login (eigenes Inkrement).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prover legt zuerst Unit-Tests fuer JWKS-Validierung und gRPC-Auth-Fehlerabbildung an; RED-Nachweis vor Implementierung versioniert
- [x] #2 Smith implementiert Bearer-Auth/JWKS-Validierung und Integration in die Backend-App bis GREEN, ohne Prover-Tests zu veraendern
- [x] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [x] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
TASK-59 abgeschlossen (2026-12-28): PR #43, Merge cc84aa9. Commits: 571c112 (Geruest smith), 1c5a9e5 (53 Tests prover, RED 50 failed/3 passed), 2d55a74 (RED-Nachweis governance), 793a4a7 (Implementierung smith), d5088e6 (Doku governance). 320 Tests, 13 Gates gruen, Validator gruen mit Hinweis (F1-F4). Worktree/Branch aufgeraeumt, Sync 0/0.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: validator
created: 2026-12-28T20:07:47Z

---

Validator-Votum TASK-59 (HEAD d5088e6, Basis 1fb7f1b): gruen mit Hinweis.
Gates (alle Exit 0): pytest tests/unit 320 passed; ruff check; ruff format --check; pyright 0 errors; shellcheck; taplo; yamllint; bats 22 ok; check-docs --strict 580 Links/Anker; skills-review-check --strict 84 Skills; doctor.sh Exit 0; uv lock --check; git diff --check 1fb7f1b..HEAD. Logs: tmp/validator-task59/.
Hinweise (nicht blockierend): F1 veralteter FailClosedAuthValidator-Docstring in services/backend/auth.py (TASK-59-Bezug); F3 HttpJwksFetcher.fetch ohne direkten Unit-Test (Validator ueber Fakes getestet); F4 Fakes zwischen test_auth_validator.py und test_backend_auth.py dupliziert; F2 Trailer-Leerzeile wie in Historie.
Vertrag bestaetigt: RS256+kid, Claims exp/iat/iss/aud/sub/typ, typ=at+jwt, aud exakt ein String, Rollen admin/user sonst PermissionDeniedError, JWKS-Cache nach kid mit einmaligem Reload und 30-s-Cooldown, preload() best-effort, kein Lifespan-Preload, Default JwksAuthValidator, Settings AUTH_JWKS_URL/AUTH_ISSUER, owner_* nur aus Token. TDD/RED-Nachweis docs/nachweise/task-59-red.txt (1c5a9e5 vor 793a4a7).

---
<!-- COMMENTS:END -->
