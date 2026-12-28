---
id: TASK-58
title: 'Restart v2: Backend-App, gRPC-Server, Worker und OpenTelemetry'
status: To Do
assignee: []
created_date: '2026-12-28T16:21:07Z'
labels: []
dependencies:
  - TASK-55
  - TASK-56
  - TASK-57
references:
  - docs/architecture.md
  - docs/adr/ADR-013-grpc-statt-soap.md
  - docs/superpowers/specs/2026-12-09-calcops-design.md
  - docs/observability.md
priority: high
type: feature
ordinal: 219000
workflow_history:
  - at: '2026-12-28T16:21:07Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Backend-Inkrement 3 (abhaengig von TASK-55, TASK-56, TASK-57). Basis: docs/architecture.md, docs/adr/ADR-013-grpc-statt-soap.md, docs/superpowers/specs/2026-12-09-calcops-design.md Abschnitt 4.3-4.4 und 6, docs/observability.md, docs/security.md. In einem Worktree/Branch per TDD: services/backend/app.py mit create_backend_app (FastAPI-App mit GET /healthz auf Port 8001, gemaess calcops-design 4.4 Pruefung von Datenbank und MQ; grpc.aio.server auf BACKEND_GRPC_PORT Default 50051 mit Grace 5 s im Lifespan, registriert calculator.CalculatorService/SubmitCalculation); Servicer validiert via SubmitCalculationCommand (INVALID_ARGUMENT mit deutscher Detailmeldung), Ueberlast -> UNAVAILABLE mit RetryInfo 5 s, sonst Worker.schedule und Response calculation_id/status accepted; Worker (asyncio-Tasks, Semaphore WORKER_MAX_CONCURRENCY 16, Pending-Limit WORKER_MAX_PENDING 128, OTel-Kontext uebertragen; Reihenfolge Dispatch via HttpCalculationClient -> DB-Insert -> MQ-Publish; bei Fehler publish_error INTERNAL_ERROR/'Berechnung fehlgeschlagen', kein DB-Eintrag, kein Erfolgs-Payload); OTel: Span calculator.dispatch mit calculation.id, calculation.operator, calculation.service; Counter calculator.backend.calculations, Histogramm calculator.backend.compute.duration (ms inklusive Dispatch); HTTPXClientInstrumentor aktivieren (opentelemetry-instrumentation-httpx); Auth-Validator als injizierbare Schnittstelle (produktive JWKS-Pruefung folgt in TASK-59). Tests tests/unit/test_worker.py, tests/unit/test_backend_app.py, tests/unit/test_backend_telemetry.py mit benannten Fakes. Out of scope: JWKS/Auth (TASK-59), Frontend/WebUI, Compose-Stack/Observability-Stack.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Unit-Tests fuer Worker, Backend-App/gRPC und Telemetrie an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert App, gRPC-Server, Worker, Fehlerabbildung, Span, Metriken und httpx-Instrumentierung inkl. Abhaengigkeiten bis GREEN, ohne Prover-Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->
