---
id: TASK-3
title: >-
  Backend-Service — SOAP-1.1/WSDL-Server, Async-Worker (DB vor MQ) &
  PostgreSQL-Init
status: Done
assignee: []
created_date: '2026-12-06 16:02'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 3000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implementiert services/backend mit WSDL-Endpunkt, SOAP-1.1-Server (202 Accepted bzw. SOAP-Fault bei ungueltiger Eingabe), asynchronem Worker mit DB-Persistenz vor Redis-XADD und Fehler-Event bei DB-Ausfall sowie services/db-Init-Schema inkl. otel_monitor-Rolle.
<!-- SECTION:DESCRIPTION:END -->
