---
id: TASK-12
title: OTel-Collector Debug-Exporter fuer otel-mcp schaltbar einbinden
status: Done
assignee: []
created_date: '2026-12-06 20:34'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 12000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der Collector definiert einen standardmaessig inaktiven OTLP/HTTP-JSON-Exporter otlphttp/otel_mcp (Endpoint http://host.containers.internal:4319); die markierte Toggle-Zeile in der traces-Pipeline wird per scripts/toggle-otel-debug.sh on|off|status umgeschaltet, per yamllint validiert und bei laufendem Collector via SIGHUP live neu geladen. Bats- und Playwright-E2E-Nachweise decken Umschaltung und echten Trace-Fluss zu otel-mcp ab.
<!-- SECTION:DESCRIPTION:END -->
