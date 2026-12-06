---
id: TASK-10
title: Frontend OTel-Selbsttracing fuer /otel/** unterdruecken
status: Done
assignee: []
created_date: '2026-12-06 20:02'
updated_date: '2026-12-06 21:50'
labels: []
milestone: m-0
dependencies: []
ordinal: 10000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der Frontend-Service erzeugte fuer den OTLP-Ingest eigene Spans: FastAPI-Spans fuer POST /otel/v1/traces und GET /otel/** sowie HTTPX-Client-Spans beim Weiterleiten an den Collector. Dadurch entstanden pro Browser-Span zusaetzliche Selbstspans. FastAPIInstrumentor.instrument_app erhaelt nun excluded_urls=/otel/.*, sodass /otel/** vollstaendig aus dem ASGI-Tracing faellt, waehrend die REST-Endpunkte /api/calculate und der Verlaufs-Endpunkt weiterhin instrumentiert bleiben. OtelGateway.forward_traces kapselt den Collector-POST in suppress_instrumentation aus opentelemetry-instrumentation, damit HTTPXClientInstrumentor keinen Forwarding-Span mehr erzeugt. Abgesichert durch Unit-Tests mit InMemorySpanExporter in tests/unit/test_frontend_api.py sowie die Live-Verifikation ueber scripts/run-e2e.sh --keep-up: Ein einzelner 1-Span-OTLP-Payload erhoeht accepted_spans exakt um +1.
<!-- SECTION:DESCRIPTION:END -->
