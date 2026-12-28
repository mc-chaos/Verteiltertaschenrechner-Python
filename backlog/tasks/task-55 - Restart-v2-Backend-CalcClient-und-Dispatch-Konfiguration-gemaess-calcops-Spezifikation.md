---
id: TASK-55
title: >-
  Restart v2: Backend-CalcClient und Dispatch-Konfiguration gemaess
  calcops-Spezifikation
status: Done
assignee: []
created_date: '2026-12-28T15:50:38Z'
updated_date: '2026-12-28T16:16:32Z'
field_updated_at:
  content: '2026-12-28T16:16:32.850Z'
  status: '2026-12-28T16:16:32.850Z'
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
  - at: '2026-12-28T16:16:32Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), zweiter Neuentwicklungs-Inkrement nach TASK-54 (PR #31, Merge 547db62). Basis: docs/superpowers/specs/2026-12-09-calcops-design.md Abschnitt 4.1-4.3 und 6 sowie docs/architecture.md (Backend-Dispatch). In einem Worktree/Branch per TDD: services/backend/calc_client.py mit Protokoll und HTTP-Implementierung (httpx.AsyncClient + Mapping Operator auf Endpunkt-URLs, await client.compute(operator, operand_a, operand_b) -> formatierter Ergebnis-String); Endpunkt-Konfiguration CALC_SERVICE_ADD_URL/SUB/MUL/DIV (Defaults http://calc-add|sub|mul|div:8002/compute) und CALC_CLIENT_MAX_ATTEMPTS (Default 3, erlaubt 1..3, sonst Start-Abbruch mit klarer deutscher Fehlermeldung); Zeitlimits Connect 0.4s, Read 0.8s, Write 0.8s, Pool 0.4s; harte Obergrenze 1.2s pro Versuch via asyncio.timeout(1.2); Backoff 150ms nach erstem Fehlversuch und 400ms nach zweitem; Retry nur bei Transportfehlern, Zeitueberschreitungen und HTTP 5xx, kein Retry bei 4xx; Fehlerabbildung (nach ausgeschoepften Versuchen oder 4xx Fehler werfen); Gesamtbudget 3x1.2s+0.15s+0.4s=4.15s unter 4.5s (Test). Tests tests/unit/test_calc_client.py gemaess Spec Abschnitt 6: Weiterleitung je Operator, Retry bei Transportfehlern und 5xx, kein Retry bei 4xx, Zeitueberschreitung und Fehlerabbildung, Einhaltung des Zeitbudgets unter 4.5s. Die httpx-Instrumentierung aus Spec 4.4 (Aktivierung im Backend-App-Start) sowie Worker-Fehlerabbildung (INTERNAL_ERROR/Berechnung fehlgeschlagen), Span calculator.dispatch mit calculation.id und Backend-App/gRPC/DB/MQ folgen in spaeteren Inkrementen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prover legt zuerst tests/unit/test_calc_client.py gemaess calcops-Spezifikation Abschnitt 4 und 6 an; RED-Nachweis vor Implementierung versioniert
- [x] #2 Smith implementiert services/backend/calc_client.py inkl. Konfiguration, Retry, Timeouts und Fehlerabbildung bis GREEN, ohne Prover-Tests zu veraendern; keine neue Abhaengigkeit notwendig (httpx-Instrumentierung gemaess Spec 4.4 folgt im Backend-App-Inkrement)
- [x] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates (u. a. pytest, ruff/format, pyright 0, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh) gruen
- [x] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status und Workroot-Zwischenmeldung
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Worktree feature/TASK-55-restart-calc-client. 2. Smith: Geruest + ggf. Abhaengigkeiten. 3. Prover: tests/unit/test_calc_client.py (RED) + RED-Nachweis. 4. Smith: Implementierung bis GREEN. 5. Governance: CHANGELOG/Doku. 6. Validator: alle Gates. 7. PR/CI/Merge, Worktree/Branch aufraeumen, Backlog pflegen, Workroot melden.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umgesetzt in Commits b6df754 (Smith: Geruest services/backend/__init__.py, config.py, calc_client.py), 8c4843d (Prover: 29 Tests tests/unit/test_calc_client.py), 42837a9 (Governance: RED-Nachweis docs/nachweise/task-55-red.txt, 29 failed in 0.30s gegen 8c4843d), 25a027e (Smith: Implementierung config.py/calc_client.py), 46349dc (Governance: CHANGELOG/README); PR #34, Merge 9b6bdb4. Umfang: CalcDispatchSettings.from_env (CALC_SERVICE_ADD|SUB|MUL|DIV_URL Defaults http://calc-add|sub|mul|div:8002/compute, CALC_CLIENT_MAX_ATTEMPTS 1..3 sonst ValueError 'CALC_CLIENT_MAX_ATTEMPTS muss eine Ganzzahl von 1 bis 3 sein.'), HttpCalculationClient (POST JSON operand_a/operand_b, Timeout connect 0.4/read 0.8/write 0.8/pool 0.4 s, asyncio.timeout(1.2), Backoff 0.15/0.4 s, Retry nur Transport/Timeout/5xx, kein Retry 4xx, CalculationUnavailableError, Ergebnis-String result). 29 neue Tests, gesamt 139 passed; RED-Nachweis 29 failed. Unabhaengiger Validator: 13/13 Gates Exit 0 (pytest 139 passed, ruff/format, pyright 0, shellcheck, taplo, yamllint, bats 22 ok, check-docs --strict 578, skills-review --strict 84, doctor 54 ok/0 Fehler, uv lock --check, git diff --check). Keine neue Abhaengigkeit; httpx-Instrumentierung (Spec 4.4) folgt im Backend-App-Inkrement. Sync 0/0.
<!-- SECTION:NOTES:END -->
