---
id: decision-2
title: 'Q1: Interpretation der M2-Planning-Gate-Angabe'
date: '2026-12-29T21:54:42Z'
status: proposed
---
## Context

<!-- SECTION:CONTEXT:BEGIN -->
Mensch hat am 2026-12-29 OpenAI Routing als ausdrücklich autorisierte M2-Baseline-Ausnahme freigegeben. Der Milestone m-2 wurde mit Planning-Gate-Status: PENDING angelegt, bevor TASK-68.3.1 geprüft wurde. TASK-68.3.1 ist inzwischen Done und dokumentiert Planning-Gate: PASS; milestone list zeigt m-2 aktiv. Die aktuelle CLI-Hilfe enthält keinen Milestone-Edit- oder Beschreibungs-Update-Befehl.
<!-- SECTION:CONTEXT:END -->

## Decision

<!-- SECTION:DECISION:BEGIN -->
Q1: Ist PENDING im Milestone-Text als Erstellungs-Snapshot zu behandeln oder als aktueller Gate-Status, der M2 blockiert?
<!-- SECTION:DECISION:END -->

## Consequences

<!-- SECTION:CONSEQUENCES:BEGIN -->
Wenn Erstellungs-Snapshot: Task-Gate bleibt die aktuelle Quelle und M2-Dokumentations-/Changelog-Arbeit kann fortgesetzt werden, ohne die Milestone-Datei direkt zu editieren. Wenn aktueller Status: M2 bleibt blockiert, bis ein unterstützter CLI-Updateweg für die Beschreibung gefunden oder freigegeben ist. Keine direkte Backlog-Dateiänderung wird hiermit autorisiert.
<!-- SECTION:CONSEQUENCES:END -->

## Alternatives

<!-- SECTION:ALTERNATIVES:BEGIN -->
A: PENDING ist ein historischer Wert zum Erstellungszeitpunkt; TASK-68.3.1 PASS ist aktuell. B: PENDING gilt als aktueller Widerspruch; M2 bleibt bis zu einem unterstützten Updateweg blockiert.
<!-- SECTION:ALTERNATIVES:END -->

