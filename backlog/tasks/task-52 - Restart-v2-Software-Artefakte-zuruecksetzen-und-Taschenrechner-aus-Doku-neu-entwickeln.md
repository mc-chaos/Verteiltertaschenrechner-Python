---
id: TASK-52
title: >-
  Restart v2: Software-Artefakte zuruecksetzen und Taschenrechner aus Doku neu
  entwickeln
status: In Progress
assignee: []
created_date: '2026-12-28T14:44:42Z'
updated_date: '2026-12-29T01:18:40Z'
field_updated_at:
  content: '2026-12-29T01:18:40.120Z'
labels: []
dependencies: []
priority: high
type: feature
ordinal: 213000
workflow_history:
  - at: '2026-12-28T14:44:42Z'
    status: In Progress
  - at: '2026-12-28T15:47:33Z'
    checked: {ac: [1, 2, 3]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Neuer Testlauf / Restart v2). E2-Sync vor Beginn war erfuellt (main = origin/main = a58ab7c, 0/0). In einem neuen Branch nach Projektkonvention (feature/TASK-52-restart-v2) und Worktree alle Software-Artefakte des bisherigen Taschenrechners loeschen (Code/Services, softwarebezogene Tests, Build-/Stack-Artefakte), sodass Projekt-Dokumentation, ADRs/PDRs, README, AGENTS.md, Workflow-/Pipeline-Vorgaben und Backlog-Basis erhalten bleiben; _tpl_Project und Workroot nicht anfassen. Danach Entwicklung des Taschenrechners auf Basis der vorhandenen Dokumentation neu starten und Workflow/Rollen/Pipeline einhalten (Backlog-First, Worktrees, TDD, Gates, PR/CI, Merge). Zwischenstaende und Abschluss mit Belegen an Workroot melden.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 E2-Sync vor Beginn 0/0 geprueft; Branch nach Projektkonvention und isolierter Worktree angelegt
- [x] #2 Software-Artefakte des Taschenrechners entfernt; Doku, ADRs, PDRs, README, AGENTS.md, Workflow-/Pipeline-Vorgaben und Backlog-Basis erhalten; _tpl_Project/Workroot unberuehrt
- [x] #3 Gate- und Workflow-Infrastruktur nach dem Reset funktionsfaehig (Gates gruen bzw. dokumentiert angepasst)
- [ ] #4 Neuentwicklung aus den vorhandenen Spezifikationen gestartet: lauffaehiger Taschenrechner-Kern mit Tests und Doku gemaess Spezifikation
- [ ] #5 Integration per PR/CI und Merge, Sync 0/0 am Ende, Backlog-Status gepflegt und Bericht an Workroot
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Phase 1: Reset-Branch/Worktree, Bestandsanalyse und Klassifikation, Software-Artefakte loeschen, Doku-/Gate-Infrastruktur anpassen, PR/Merge. Phase 2: Spezifikationen sichten, Backlog-Tasks fuer Neuentwicklung anlegen, TDD-Neuaufbau (Domain/CalcOps, Backend/gRPC, Frontend/WebUI, Auth, Observability/Stack) mit Worktrees, Gates, PR/Merge; Zwischenmeldung an Workroot.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Reset-Phase abgeschlossen: Commits 44662ec, 6cf7735, 60bd949, 43bc839, 801fd8c, 3416736 auf Basis 465f568; PR #29, Merge 77de3ea. 132 Dateien geaendert (+85/-31053), 119 Software-/Stack-/Testdateien entfernt (services/**, Software-Tests, podman-compose.yml, .dockerignore, 7 Betriebsskripte); Doku/ADRs/PDRs/AGENTS/Workflow/Backlog erhalten. Gates 13/13 Exit 0; Sync 0/0. Phase 2: TASK-54 (Decimal-Kern + CalcOps-Service) umgesetzt und gemergt: Commits bfc8103..f2857f7, PR #31, Merge 547db62; 110 Unit-Tests gruen, 13/13 Gates, Sync 0/0. Weitere Inkremente (Backend/gRPC, Frontend/WebUI, Auth, Observability/Stack) folgen.

Phase 2b: TASK-55 (Backend-CalcClient/Dispatch) umgesetzt und gemergt: Commits b6df754..46349dc, PR #34, Merge 9b6bdb4. services/backend/config.py (CalcDispatchSettings.from_env) und services/backend/calc_client.py (HttpCalculationClient mit Timeouts 0.4/0.8/0.8/0.4 s, asyncio.timeout 1.2 s, Backoff 0.15/0.4 s, Retry Transport/Timeout/5xx, kein 4xx-Retry); 29 neue Tests, gesamt 139 passed; 13/13 Gates Exit 0; RED-Nachweis docs/nachweise/task-55-red.txt. httpx-Instrumentierung (Spec 4.4) folgt im Backend-App-Inkrement. Weitere Inkremente: Backend-App/gRPC/DB/MQ (inkl. Worker-Fehlerabbildung, Span calculator.dispatch, httpx-Instrumentierung), Frontend/WebUI, Auth, Observability/Stack.

Phase 2c: TASK-56 (Shared-Modelle und gRPC-Proto-Vertrag) umgesetzt und gemergt: Commits 2e7802e..32817ea, PR #37, Merge cb4cc40. services/shared/proto/calculator.proto + eingecheckte Stubs (calculator_pb2.py, calculator_pb2_grpc.py), services/shared/models.py (SubmitCalculationCommand), Abhaengigkeiten grpcio/protobuf/pydantic + grpcio-tools (dev); 48 neue Tests, gesamt 187 passed; 13/13 Gates; RED-Nachweis docs/nachweise/task-56-red.txt. Naechste Backend-Tasks: TASK-57 (DB/MQ), TASK-58 (App/gRPC/Worker/OTel), TASK-59 (Auth/JWKS). Danach Frontend/WebUI, Observability/Stack.

Phase 2d: TASK-57 (Backend-DB/MQ) umgesetzt und gemergt: Commits 3fc9881..2544f82, PR #39, Merge da33545. SQL-Migrationen 000/001/003/004 (calculations, Owner/Status, owner NOT NULL, Index-Drop), apply_migrations (schema_migrations, SHA-256-Checksummen, Advisory-Lock), SQLCommenter-traceparent, reset_stateless_pg_connection, CalculationRecord + CalculationRepository.insert_calculation, ResultStreamPublisher (calc:result:<id>, MAXLEN 1, TTL 60); 40 neue Tests, gesamt 227 passed; 13/13 Gates; RED-Nachweis docs/nachweise/task-57-red.txt. Naechste Backend-Tasks: TASK-58 (App/gRPC/Worker/OTel), TASK-59 (Auth/JWKS); danach Frontend/WebUI, Observability/Stack.

Phase 2e: TASK-58 (Backend-App/gRPC-Server/Worker/OTel) umgesetzt und gemergt: Commits 23f45da..247b088, PR #41, Merge 7fdbc79. services/backend/app.py (create_backend_app, FastAPI /healthz DB+MQ 200/503, CalculatorServicer mit Fehlerabbildung INVALID_ARGUMENT/UNAUTHENTICATED/PERMISSION_DENIED/UNAVAILABLE+RetryInfo 5 s/INTERNAL, gRPC-Lifespan Grace 5 s), worker.py (CalculationWorker: asyncio-Tasks, Semaphore 16, Pending 128, OTel-Kontext, Dispatch->DB-Insert->MQ-Publish, Fehlerpfad publish_error Berechnung fehlgeschlagen), telemetry.py (Span calculator.dispatch mit calculation.id/operator/service, Counter calculator.backend.calculations, Histogramm calculator.backend.compute.duration, HTTPXClientInstrumentor), auth.py (TokenIdentity, AuthValidatorProtocol, FailClosedAuthValidator bis TASK-59), config.py (BackendSettings.from_env inkl. BACKEND_GRPC_PORT 50051, Worker-/DB-/MQ-/OTel-Variablen); Abhaengigkeit opentelemetry-instrumentation-httpx; 40 neue Tests, gesamt 267 passed; 13/13 Gates; RED-Nachweis docs/nachweise/task-58-red.txt. Naechster Task: TASK-59 (Bearer-Auth/JWKS); danach Frontend/WebUI, Observability/Stack.

Phase 2f erledigt (2026-12-28): TASK-59 (Backend Bearer-Auth/JWKS) gemergt PR #43, Merge cc84aa9. Naechste Inkremente: Frontend/WebUI (TASK-60...) und Observability/Stack; Abschluss TASK-52 AC4/AC5 danach.

Phase 2g geplant (2026-12-28): Naechste Frontend-/Stack-Inkremente als TASK-60 (Auth-BFF/Session/Token-Aussteller/Admin), TASK-61 (Berechnungs-API/gRPC/Redis/OTel-Gateway), TASK-62 (WebUI/Nginx), TASK-63 (Compose/Container/Collector/E2E) angelegt.

Phase 2h erledigt (2026-12-28): TASK-60 (Frontend Auth-BFF/Session/Token-Aussteller/Admin) gemergt PR #48, Merge e836bfd (Commits 446bd29..9847870); 159 neue Tests, gesamt 479 passed; 13/13 Gates; RED-Nachweis docs/nachweise/task-60-red.txt; Validator gruen ohne Befund (F1-F5 behoben). Naechster Task: TASK-61 (Frontend Berechnungs-API, gRPC-Client, Redis-XREAD und OTel-Gateway), danach TASK-62 (WebUI/Nginx), TASK-63 (Compose/Collector/E2E).

Phase 2i: TASK-61 (Frontend Berechnungs-API, gRPC-Client, Redis-XREAD, OTel-Gateway) Done, PR #50, Merge 86dfe65; 650 Unit-Tests, 13/13 Gates; F5 Telemetrie/Client-Adresse als TASK-65 angelegt.

Phase 2j erledigt (2026-12-29): TASK-62 (WebUI zweigeteilte Oberflaeche und Nginx-Proxy) gemergt PR #52, Merge d08ac94; 737 Unit-Tests, 13/13 Gates; Validator GRUEN nach ROT (F1/F2 behoben); naechster Task TASK-63 (Compose/Container/Collector/E2E), danach TASK-52 AC4/AC5 und Abschlussmeldung an Workroot.
<!-- SECTION:NOTES:END -->
