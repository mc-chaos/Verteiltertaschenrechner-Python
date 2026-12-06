---
id: TASK-11
title: Einheitliche Trace-ID fuer Initial-Load und Berechnung
status: Done
assignee: []
created_date: '2026-12-06 20:28'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 11000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Nginx injiziert beim initialen GET / seine eigene Trace-ID als otel-traceparent-Meta-Tag; der Browser uebernimmt sie fuer den initialen Historien-Request. Berechnung und Folge-Historien-Request laufen in einem gemeinsamen Browser-Interaction-Span. otel_trace_context propagate extrahiert den Browser-Kontext und injiziert Nginx' Child-Span an das Frontend, ohne doppelte traceparent-Header. Statische Assets und /healthz sind ungetract. Abgesichert durch Unit-Tests in tests/unit/test_webui_assets.py, Playwright-E2E-Trace-Assertions und Live-Verifikation im Collector (gleiche Trace-ID in Nginx, Frontend und Backend).
<!-- SECTION:DESCRIPTION:END -->
