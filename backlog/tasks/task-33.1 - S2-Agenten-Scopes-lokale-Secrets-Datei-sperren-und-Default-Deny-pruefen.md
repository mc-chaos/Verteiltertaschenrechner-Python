---
id: TASK-33.1
title: 'S2: Agenten-Scopes - lokale Secrets-Datei sperren und Default-Deny pruefen'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 06:03'
labels:
  - sicherheit
  - agenten
dependencies: []
parent_task_id: TASK-33
ordinal: 85000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: read-Deny deckt nur Env-Dateien ab; die lokale Secrets-Datei ist fuer Subagenten lesbar. Vorschlag: Deny auf die Secrets-Dateien und Zertifikatsverzeichnisse, langfristig Default-Deny mit Allowlist.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Die lokale Secrets-Datei ist fuer alle Subagenten unlesbar
- [ ] #2 Zertifikatsverzeichnisse sind gesperrt
- [ ] #3 Die Aenderung ist gegen die Rolle-Tabelle in docs/workflow.md abgeglichen
<!-- AC:END -->
