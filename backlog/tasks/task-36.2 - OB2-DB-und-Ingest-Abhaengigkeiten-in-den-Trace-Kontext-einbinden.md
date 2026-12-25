---
id: TASK-36.2
title: 'OB2: DB- und Ingest-Abhaengigkeiten in den Trace-Kontext einbinden'
status: Done
assignee: []
created_date: '2026-12-18 19:38'
updated_date: '2026-12-19 05:25'
labels:
  - observability
dependencies: []
parent_task_id: TASK-36
ordinal: 135000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Session- und User-Abfragen setzen keinen SQLCommenter - pg_otel erzeugt Wurzel-Spans; /otel/**-Dependencies erzeugen ebenfalls Wurzel-Spans.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 DB-Abfragen aus Auth-Pfaden sind dem eingehenden Trace zugeordnet
- [ ] #2 Der OTLP-Ingest erzeugt wie dokumentiert keine Wurzel-Spans oder die Luecke ist dokumentiert
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
SQL mit traceparent-Kommentar in Session-/User-Repositories; /otel/** ist bereits vom Tracing ausgeschlossen und dokumentiert.
<!-- SECTION:NOTES:END -->
