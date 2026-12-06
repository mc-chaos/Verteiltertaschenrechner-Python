---
id: TASK-4
title: >-
  Frontend-Service — REST-API, Async-SOAP-Client, Redis-XREAD, DB-Verlauf &
  OTel-Gateway
status: Done
assignee: []
created_date: '2026-12-06 16:02'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 4000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implementiert services/frontend mit POST /api/calculate, GET /api/verlauf (max. 10 Eintraege), GET /api/health, POST /otel/v1/traces (max. 256 KiB), asynchronem SOAP-1.1-Client, Redis-XREAD-Warten auf calc:result-Schluessel, PostgreSQL-Top-10-Verlauf und gRPC-Relay zum otel-collector.
<!-- SECTION:DESCRIPTION:END -->
