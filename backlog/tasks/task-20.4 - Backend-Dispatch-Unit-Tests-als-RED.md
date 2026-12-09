---
id: TASK-20.4
title: 'Backend-Dispatch: Unit-Tests als RED'
status: In Progress
assignee:
  - '@prover'
created_date: '2026-12-09 20:18'
updated_date: '2026-12-09 20:31'
labels: []
dependencies: []
parent_task_id: TASK-20
ordinal: 24000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Fehlschlagende Tests fuer den neuen Dispatch-Client und Anpassung der bestehenden Backend-Tests an den ausgelagerten Berechnungsfluss.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 tests/unit/test_calc_client.py deckt Weiterleitung, Retry, Zeitlimit und Fehler-Mapping ab
- [ ] #2 tests/unit/test_backend_soap.py erwartet keine lokale Berechnung mehr im Backend
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
created: 2026-12-09 20:31
---
RED steht (Prover). Neu: tests/unit/test_calc_client.py (Routing je Operator, Festkomma-Versand, Retry Transport/5xx mit 3 Versuchen, kein Retry bei 4xx, max_attempts=1 ohne Backoff, Hard-Cap bei Hang, Zeitbudget-Invariante <=4,5s aus beobachteten asyncio.timeout/sleep-Werten, Config-Defaults und Startabbruch). Angepasst: tests/unit/test_backend_soap.py (FakeCalculationClient wird via CalculationWorker(calc_client=...) injiziert; Reihenfolge compute->insert->publish_success; neuer Test Client-Fehler => INTERNAL_ERROR/Berechnung fehlgeschlagen ohne DB-Eintrag; Span calculator.dispatch mit calculation.id/operator/service=calc-mul, calculator.compute entfaellt im Backend). RED-Nachweis: pytest beide Dateien => Exit 2 (ModuleNotFoundError services.backend.calc_client, Collection-Error); pytest test_backend_soap.py allein => Exit 1, 6 failed (TypeError: unexpected keyword argument 'calc_client'), 11 passed (unveraenderte Pruefungen). ruff check und format --check => Exit 0. Logs: tmp/task-20-4-red.log, tmp/task-20-4-red-soap.log. Hinweis fuer Smith: create_backend_app muss ohne calc_client-Parameter funktionieren (Tests ersetzen app.state.worker); calculation.service muss auch mit injiziertem Fake-Client aus den Settings-URLs stammen.
---
<!-- COMMENTS:END -->
