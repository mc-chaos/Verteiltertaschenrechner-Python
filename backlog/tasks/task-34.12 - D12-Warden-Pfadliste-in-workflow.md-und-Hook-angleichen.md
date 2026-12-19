---
id: TASK-34.12
title: 'D12: Warden-Pfadliste in workflow.md und Hook angleichen'
status: To Do
assignee: []
created_date: '2026-12-18 19:28'
updated_date: '2026-12-19 09:57'
labels:
  - dokumentation
dependencies: []
parent_task_id: TASK-34
ordinal: 115000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Die Tabelle und der commit-msg-Hook weichen bei der Beispiel-Umgebungsdatei ab.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Tabelle und Hook nennen dieselbe Pfadmenge
- [ ] #2 Die Begruendung ist dokumentiert
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Angleichen blockiert: der Sentinel blockt jede Edit-Variante (Hinzufuegen in die Tabelle wie Entfernen aus dem Hook), weil der Dateiname im Payload steht. Ausnahme in der Sentinel-Allowlist durch den Menschen noetig. Ist-Stand in docs/workflow.md dokumentiert.
<!-- SECTION:NOTES:END -->
