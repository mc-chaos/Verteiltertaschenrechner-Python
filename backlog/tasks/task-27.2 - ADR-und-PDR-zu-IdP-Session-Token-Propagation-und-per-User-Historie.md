---
id: TASK-27.2
title: 'ADR und PDR zu IdP, Session, Token-Propagation und per-User-Historie'
status: Done
assignee: []
created_date: '2026-12-15 18:09'
updated_date: '2026-12-17 20:04'
labels: []
dependencies: []
parent_task_id: TASK-27
ordinal: 39000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Architekturentscheidungen und Produktentscheidungen dokumentieren.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 ADR fuer die IdP-Wahl, die TLS-Terminierung und die Token-Propagation liegen vor und sind indexiert.
- [ ] #2 Ein PDR beschreibt Rollen und per-User-Historie.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Abschluss (Backlog-Lane): Beleg ADRs vorhanden: docs/adr/ADR-009-lokale-session-auth-und-token-aussteller.md, docs/adr/ADR-010-session-store-postgresql.md, docs/adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md. AC 1 nicht abgehakt: im Repo kein dedizierter TLS-Terminierungs-ADR und keine ADR-Indexierung (docs/adr/README.md fehlt) nachweisbar; IdP-Wahl/Token-Ansatz ist in ADR-009 dokumentiert. AC 2 nicht abgehakt: keine lokale PDR-Datei unter docs/adr/ nachweisbar (Rollen/per-User-Historie sind in Spec/ADR-009 referenziert).
<!-- SECTION:NOTES:END -->
