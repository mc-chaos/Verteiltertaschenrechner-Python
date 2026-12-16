---
id: TASK-27.6.6
title: Startnutzer-Seed
status: In Progress
assignee: []
created_date: '2026-12-15 22:12'
updated_date: '2026-12-15 22:12'
labels: []
dependencies: []
parent_task_id: TASK-27.6
ordinal: 65000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Idempotenter Seed der Startnutzer aus config/local-secrets.conf (admin, user1, user2): fehlende Konten werden mit Argon2id-Hash angelegt, vorhandene nicht ueberschrieben. Passwoerter stehen nie im Repo oder in Logs.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Erster Start legt die konfigurierten Konten an; zweiter Start aendert nichts; ohne Konfiguration bleibt der Seed aus und meldet das deutlich.
<!-- AC:END -->
