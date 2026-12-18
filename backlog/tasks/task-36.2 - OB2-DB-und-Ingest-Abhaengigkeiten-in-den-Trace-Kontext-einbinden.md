---
id: TASK-36.2
title: 'OB2: DB- und Ingest-Abhaengigkeiten in den Trace-Kontext einbinden'
status: To Do
assignee: []
created_date: '2026-12-18 19:38'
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
