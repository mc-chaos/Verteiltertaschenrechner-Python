---
id: TASK-27.6
title: 'Frontend als BFF: Session, CSRF, Token-Exchange'
status: To Do
assignee: []
created_date: '2026-12-15 18:09'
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
- [ ] #2 Session-Cookie ist HttpOnly, Secure und SameSite; zustandsaendernde Requests verlangen ein CSRF-Token.
- [ ] #3 Das Access-Token gelangt nie in Browser-JavaScript.
<!-- AC:END -->
