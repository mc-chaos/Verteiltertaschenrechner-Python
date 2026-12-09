---
id: TASK-20.7
title: Integrationstest an den neuen Berechnungsfluss anpassen
status: In Progress
assignee:
  - '@prover'
created_date: '2026-12-09 20:19'
updated_date: '2026-12-09 20:48'
labels: []
dependencies: []
parent_task_id: TASK-20
ordinal: 27000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der Integrationstest prueft den verteilten Fluss mit ausgelagerter Berechnung und durchgaengigem Trace.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 tests/integration/test_distributed_flow_and_otel.py laeuft gegen den neuen Dispatch-Pfad
- [ ] #2 Der durchgaengige Trace durch Backend und Microservice ist im Test abgesichert
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-09 20:48
---
RED: alter Harness ohne calc_client -> 5 Fehler (worker.py:181 'Kein Berechnungs-Client konfiguriert.'). Anpassung: vier calcops-Apps via Routing-ASGI-Transport + AsyncOpenTelemetryTransport in HttpCalculationClient, Worker nach Unit-Test-Muster ersetzt; Trace-Pruefung um dispatch/calc-client/calcops-Server-Spans erweitert (Server-Spans sind INTERNAL, daher kind is not CLIENT wie bisher beim Backend); neuer Fall UnreachableCalcopsTransport (max_attempts=1): error_code=INTERNAL_ERROR, detail='Berechnung fehlgeschlagen', keine Persistenz, 502; calcops-/healthz zusaetzlich untraced geprueft. GREEN: 11 passed; ruff check/format, pyright 0 Fehler. Keine Implementierung geaendert.
---
<!-- COMMENTS:END -->
