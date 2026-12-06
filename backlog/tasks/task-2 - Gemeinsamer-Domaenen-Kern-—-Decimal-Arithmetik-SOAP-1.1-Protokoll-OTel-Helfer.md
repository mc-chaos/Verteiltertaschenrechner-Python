---
id: TASK-2
title: >-
  Gemeinsamer Domaenen-Kern — Decimal-Arithmetik, SOAP-1.1-Protokoll &
  OTel-Helfer
status: Done
assignee: []
created_date: '2026-12-06 16:02'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Implementiert services/shared mit Pydantic-Modellen (Bereich -1e12 bis 1e12, max. 10 Nachkommastellen, 0-Regel bei Division), Decimal-Arithmetik mit ROUND_HALF_UP und Festkomma-Formatierung, defusedxml-basiertes SOAP-1.1-Protokoll inkl. XXE-Schutz sowie OpenTelemetry-Helfer (TracerProvider, traceparent, Span-Links, AsyncTcpRelay).
<!-- SECTION:DESCRIPTION:END -->
