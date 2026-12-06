---
id: TASK-9
title: Nginx OTel-Spans fuer /otel/** deaktivieren
status: Done
assignee: []
created_date: '2026-12-06 19:51'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 9000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der Nginx-Gateway erzeugt fuer den OTLP-Ingest eigene Spans und reicht Browser-Trace-Kontext weiter. In location = /otel/v1/traces werden otel_trace off und otel_trace_context ignore gesetzt sowie die traceparent/tracestate-Header entfernt; alle uebrigen /otel/**-URIs werden per location ^~ /otel/ mit otel_trace off und return 404 abgefangen, damit keine Nginx-Spans entstehen. Abgesichert durch Unit-Tests in tests/unit/test_webui_assets.py, nginx -t im Container und die Live-E2E-Verifikation.
<!-- SECTION:DESCRIPTION:END -->
