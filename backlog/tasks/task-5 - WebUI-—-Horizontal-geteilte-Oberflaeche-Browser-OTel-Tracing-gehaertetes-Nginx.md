---
id: TASK-5
title: >-
  WebUI — Horizontal geteilte Oberflaeche, Browser-OTel-Tracing & gehaertetes
  Nginx
status: Done
assignee: []
created_date: '2026-12-06 16:02'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 5000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implementiert services/webui mit horizontal zweigeteilter Oberflaeche (Rechner oben, letzte 10 Berechnungen unten), stabilen DOM-Selektoren fuer E2E, Browser-Traceparent/OTLP-Versand, gehaerteter nginx.conf (server_tokens off, 256k-Limit, POST-only /otel/v1/traces) und Containerfile auf nginx-unprivileged.
<!-- SECTION:DESCRIPTION:END -->
