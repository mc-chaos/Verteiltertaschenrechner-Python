---
id: TASK-60
title: 'Restart v2: Frontend Auth-BFF, Session, Token-Aussteller und Admin-Endpunkte'
status: Done
assignee: []
created_date: '2026-12-28T20:10:13Z'
updated_date: '2026-12-28T22:05:21Z'
field_updated_at:
  content: '2026-12-28T22:05:19.797Z'
  status: '2026-12-28T22:05:21.469Z'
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
  - at: '2026-12-28T22:05:17Z'
    checked: {ac: [1, 2, 3, 4]}
  - at: '2026-12-28T22:05:21Z'
    from: To Do
    status: Done
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Frontend-Inkrement 1 (abhaengig von TASK-59). Basis: docs/superpowers/specs/2026-12-15-auth-multiuser-design.md, docs/auth.md. In einem Worktree/Branch per TDD: Migrationen fuer users und sessions (id_hash, csrf_secret, expires_at, last_seen; ON DELETE CASCADE), Argon2id-Hashes, Startnutzer-Seed (admin, user1, user2) idempotent beim Start, BFF-Session-Cookies (HttpOnly, SameSite, Secure), CSRF-Double-Submit, /api/login (Rate-Limit 5/60 s pro normalisiertem Benutzernamen, 429 mit Retry-After), /api/logout, /api/session, Admin-Endpunkte /api/admin/users (GET/POST/PATCH/DELETE inkl. Selbst-Aussperrung 400, 409, 404, 422, Session-Invalidierung), Token-Aussteller RS256/JWKS (/auth/jwks, Workload-Token mit Client-Credentials inkl. Previous-Secret, RFC-8693-Token-Exchange nach calcops aud/scope invoke), /api/health. Out of scope: Berechnungs-/Historien-API, WebUI, Compose/Container.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prover legt zuerst Unit-Tests fuer Sessions/CSRF/Rate-Limit/Seed/Token-Aussteller/JWKS/Token-Exchange/Admin-Endpunkte an; RED-Nachweis vor Implementierung versioniert
- [x] #2 Smith implementiert Auth-BFF, Migrationen, Seed und Token-Aussteller bis GREEN, ohne Prover-Tests zu veraendern
- [x] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [x] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Commits 446bd29..9847870; PR #48, Merge e836bfd; 159 neue Tests (479 gesamt); 13/13 Gates Exit 0; Validator gruen ohne Befund; F1-F5 behoben (leeres/Whitespace-Passwort+Name 422, DSN im Pool genutzt, Byte-Vergleich CSRF/Client-Secret, URL-Encoding DSN-Userinfo); RED-Nachweis docs/nachweise/task-60-red.txt; Doku CHANGELOG/README/docs/auth.md.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: validator
created: 2026-12-28T22:05:15Z

---

Validator-Votum: gruen ohne Befund; 13/13 Pflichtgates Exit 0; 479 Tests passed (159 neue); F1-F5 behoben (leeres/Whitespace-Passwort+Name 422, DSN im Pool genutzt, Byte-Vergleich CSRF/Client-Secret, URL-Encoding DSN-Userinfo); RED-Nachweis docs/nachweise/task-60-red.txt.

---
<!-- COMMENTS:END -->
