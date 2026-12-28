---
id: TASK-55
title: >-
  Restart v2: Backend-CalcClient und Dispatch-Konfiguration gemaess
  calcops-Spezifikation
status: In Progress
assignee: []
created_date: '2026-12-28T15:50:38Z'
labels: []
dependencies: []
references:
  - docs/superpowers/specs/2026-12-09-calcops-design.md
  - docs/principles.md
  - docs/architecture.md
priority: high
type: feature
ordinal: 216000
workflow_history:
  - at: '2026-12-28T15:50:38Z'
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), zweiter Neuentwicklungs-Inkrement nach TASK-54 (PR #31, Merge 547db62). Basis: docs/superpowers/specs/2026-12-09-calcops-design.md Abschnitt 4.1-4.3 und 6 sowie docs/architecture.md (Backend-Dispatch). In einem Worktree/Branch per TDD: services/backend/calc_client.py mit Protokoll und HTTP-Implementierung (httpx.AsyncClient + Mapping Operator auf Endpunkt-URLs, await client.compute(operator, operand_a, operand_b) -> formatierter Ergebnis-String); Endpunkt-Konfiguration CALC_SERVICE_ADD_URL/SUB/MUL/DIV (Defaults http://calc-add|sub|mul|div:8002/compute) und CALC_CLIENT_MAX_ATTEMPTS (Default 3, erlaubt 1..3, sonst Start-Abbruch mit klarer deutscher Fehlermeldung); Zeitlimits Connect 0.4s, Read 0.8s, Write 0.8s, Pool 0.4s; harte Obergrenze 1.2s pro Versuch via asyncio.timeout(1.2); Backoff 150ms nach erstem Fehlversuch und 400ms nach zweitem; Retry nur bei Transportfehlern, Zeitueberschreitungen und HTTP 5xx, kein Retry bei 4xx; Fehlerabbildung (nach ausgeschoepften Versuchen oder 4xx Fehler werfen); Gesamtbudget 3x1.2s+0.15s+0.4s=4.15s unter 4.5s (Test); httpx-Instrumentierung. Tests tests/unit/test_calc_client.py gemaess Spec Abschnitt 6: Weiterleitung je Operator, Retry bei Transportfehlern und 5xx, kein Retry bei 4xx, Zeitueberschreitung und Fehlerabbildung, Einhaltung des Zeitbudgets unter 4.5s. Worker-Fehlerabbildung (INTERNAL_ERROR/Berechnung fehlgeschlagen), Span calculator.dispatch mit calculation.id und Backend-App/gRPC/DB/MQ folgen in spaeteren Inkrementen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst tests/unit/test_calc_client.py gemaess calcops-Spezifikation Abschnitt 4 und 6 an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert services/backend/calc_client.py inkl. Konfiguration, Retry, Timeouts, Fehlerabbildung und httpx-Instrumentierung bis GREEN, ohne Prover-Tests zu veraendern; noetige Abhaengigkeiten in pyproject.toml/uv.lock
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates (u. a. pytest, ruff/format, pyright 0, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh) gruen
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status und Workroot-Zwischenmeldung
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Worktree feature/TASK-55-restart-calc-client. 2. Smith: Geruest + ggf. Abhaengigkeiten. 3. Prover: tests/unit/test_calc_client.py (RED) + RED-Nachweis. 4. Smith: Implementierung bis GREEN. 5. Governance: CHANGELOG/Doku. 6. Validator: alle Gates. 7. PR/CI/Merge, Worktree/Branch aufraeumen, Backlog pflegen, Workroot melden.
<!-- SECTION:PLAN:END -->
