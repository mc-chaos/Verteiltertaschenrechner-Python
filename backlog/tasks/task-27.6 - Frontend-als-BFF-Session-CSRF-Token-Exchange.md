---
id: TASK-27.6
title: 'Frontend als BFF: Session, CSRF, Token-Exchange'
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-17 20:04'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 43000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Login, Callback, Logout, Session-Cookie und CSRF im Frontend umsetzen; Nutzer-Token gegen Backend-Token tauschen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 GET /login, GET /oauth2/callback und POST /logout sind umgesetzt.
- [x] #2 Session-Cookie ist HttpOnly, Secure und SameSite; zustandsaendernde Requests verlangen ein CSRF-Token.
- [x] #3 Das Access-Token gelangt nie in Browser-JavaScript.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Abschluss (Backlog-Lane): Alle Subtasks Done (27.6.1–27.6.8). AC 2/3 belegt (Session-Cookie/CSRF-Schutz, kein Access-Token im Browser-JS; BFF/Session-Design + Tests). AC 1 nicht wörtlich abgehakt: umgesetzt wurde lokale Session-Auth (POST /api/login, POST /api/logout, /api/session) statt OIDC-Redirect/Callback (GET /login, GET /oauth2/callback) gemäß Phase-1/ADR-009.
<!-- SECTION:NOTES:END -->
