---
id: TASK-27.6.3
title: Token-Aussteller und JWKS
status: In Progress
assignee: []
created_date: '2026-12-15 19:36'
updated_date: '2026-12-15 19:36'
labels: []
dependencies: []
parent_task_id: TASK-27.6
ordinal: 59000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Lokaler RS256-Token-Aussteller im Frontend-Prozess: kurzlebige dienst-interne Tokens (iss, sub, exp, iat, aud, typ=at+jwt, scope, name, role) und oeffentliches JWKS unter GET /auth/jwks. Kein privates Schluesselmaterial im Repo.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Tokens sind RS256-signiert und audience-gebunden; JWKS liefert nur oeffentliche Schluesselparameter; GET /auth/jwks antwortet ohne Auth mit einem gueltigen JWK-Set.
<!-- AC:END -->
