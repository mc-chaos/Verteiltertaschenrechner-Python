---
id: TASK-27.6.7
title: Admin-Nutzerverwaltung
status: In Progress
assignee: []
created_date: '2026-12-15 22:12'
updated_date: '2026-12-16 00:18'
labels: []
dependencies: []
parent_task_id: TASK-27.6
ordinal: 66000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Admin-CRUD fuer Nutzer unter /api/admin/users: Liste, Anlegen, Rollen-/Status-/Passwort-Aenderung, Loeschen. Alle Endpunkte mit Session (GET) bzw. Session+CSRF (schreibend); Nicht-Admin 403, unbekannte ID 404, doppelter Nutzername 409, Selbst-Deaktivierung/-Loeschung 400. Rollenwechsel und Deaktivierung loeschen alle Sessions des Nutzers (delete_for_user). ADR dokumentiert die Entscheidung (eigene users-Tabelle als Source of Truth).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Nicht-Admin erhaelt 403; unbekannte ID 404; Aenderung von Rolle/Status invalidiert die Sessions des Nutzers; Selbst-Aussperrung ist verhindert.
<!-- AC:END -->
