---
id: TASK-8
title: OTel-Collector Filter fuer /healthz und Live-Reload via SIGHUP
status: Done
assignee: []
created_date: '2026-12-06 19:33'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 8000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
filter/drop_healthz entfernt /healthz-Probe-Spans (inkl. FastAPI-ASGI-Child-Spans) aus der traces-Pipeline; otel-collector mountet das services/otel-Verzeichnis fuer atomare Live-Reloads; scripts/reload-otel-collector.sh validiert die Konfiguration vor SIGHUP und Bats-/E2E-Nachweise decken Filter, Reload und echte Berechnungstraces ab.
<!-- SECTION:DESCRIPTION:END -->
