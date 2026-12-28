---
id: TASK-60
title: 'Restart v2: Frontend Auth-BFF, Session, Token-Aussteller und Admin-Endpunkte'
status: To Do
assignee: []
created_date: '2026-12-28T20:10:13Z'
labels: []
dependencies:
  - TASK-59
references:
  - docs/superpowers/specs/2026-12-15-auth-multiuser-design.md
  - docs/auth.md
  - docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md
priority: high
type: feature
ordinal: 221000
workflow_history:
  - at: '2026-12-28T20:10:13Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Frontend-Inkrement 1 (abhaengig von TASK-59). Basis: docs/superpowers/specs/2026-12-15-auth-multiuser-design.md, docs/auth.md. In einem Worktree/Branch per TDD: Migrationen fuer users und sessions (id_hash, csrf_secret, expires_at, last_seen; ON DELETE CASCADE), Argon2id-Hashes, Startnutzer-Seed (admin, user1, user2) idempotent beim Start, BFF-Session-Cookies (HttpOnly, SameSite, Secure), CSRF-Double-Submit, /api/login (Rate-Limit 5/60 s pro normalisiertem Benutzernamen, 429 mit Retry-After), /api/logout, /api/session, Admin-Endpunkte /api/admin/users (GET/POST/PATCH/DELETE inkl. Selbst-Aussperrung 400, 409, 404, 422, Session-Invalidierung), Token-Aussteller RS256/JWKS (/auth/jwks, Workload-Token mit Client-Credentials inkl. Previous-Secret, RFC-8693-Token-Exchange nach calcops aud/scope invoke), /api/health. Out of scope: Berechnungs-/Historien-API, WebUI, Compose/Container.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Unit-Tests fuer Sessions/CSRF/Rate-Limit/Seed/Token-Aussteller/JWKS/Token-Exchange/Admin-Endpunkte an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert Auth-BFF, Migrationen, Seed und Token-Aussteller bis GREEN, ohne Prover-Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->
