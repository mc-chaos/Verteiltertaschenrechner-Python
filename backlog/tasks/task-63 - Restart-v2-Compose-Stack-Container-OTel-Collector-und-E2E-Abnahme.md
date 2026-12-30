---
id: TASK-63
title: 'Restart v2: Compose-Stack, Container, OTel-Collector und E2E-Abnahme'
status: In Progress
assignee: []
created_date: '2026-12-28T20:10:21Z'
updated_date: '2026-12-30T11:49:03Z'
field_updated_at:
  status: '2026-12-29T20:38:14.384Z'
  content: '2026-12-30T11:49:03.836Z'
labels: []
dependencies:
  - TASK-62
references:
  - docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md
  - docs/observability.md
  - docs/security.md
  - >-
    docs/superpowers/specs/2026-12-29-task-63-compose-collector-e2e-spec-delta.md
priority: high
type: feature
ordinal: 224000
workflow_history:
  - at: '2026-12-28T20:10:21Z'
    status: To Do
  - at: '2026-12-29T20:38:14Z'
    from: To Do
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Observability/Stack-Inkrement 4 (abhaengig von TASK-62). Basis: Spezifikationen unter docs/superpowers/specs/, docs/architecture.md, docs/observability.md, docs/security.md. In einem Worktree/Branch per TDD: Containerfiles (multi-stage, non-root, read-only, tmpfs, no-new-privileges), podman-compose.yml (edge_net/core_net, einziger Host-Port WebUI auf Loopback HTTPS 8110, healthchecks, DB-INIT/Migrationen, Redis, OTel-Collector, oteltui), OTel-Collector-Konfiguration (OTLP gRPC/HTTP TLS+OIDC, pg_otel/otlp-Ausnahmen, Filter, Batching), Start-/Betriebsskripte, E2E-Suite (Playwright: einziger exponierter Port, horizontale Zweiteilung, Login/Berechnung/Historie, OTel-Zustellung accepted_spans>0/failed_spans==0) sowie README/Doku-Abgleich. Out of scope: fruehere Inkremente.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover/E2E legt zuerst Tests und Stack-Verifikation an; RED-/Basis-Nachweis vor Implementierung versioniert
- [ ] #2 Warden/Smith implementieren Container, Compose, Collector-Konfiguration und Scripts bis GREEN, ohne Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-30: Collector-Health-Slice implemented in services/frontend/app.py and services/frontend/collector_health.py; Prover RED test `tests/unit/test_frontend_collector_health.py` first failed (5 failures, KeyError collector_healthy), then Smith GREEN. Focused `.venv/bin/pytest tests/unit/test_frontend_collector_health.py tests/unit/test_frontend_token_api.py -q --tb=short -p no:cacheprovider` exited 0 (33 passed, 1 warning); `.venv/bin/ruff check services/frontend/app.py services/frontend/collector_health.py` exit 0; `.venv/bin/ruff format --check services/frontend/app.py services/frontend/collector_health.py` exit 0 after formatting; `.venv/bin/pyright services/frontend/app.py services/frontend/collector_health.py` exit 0. No runtime/stack test or TASK-63 Test-Gate claim. Q6 still blocks runtime/browser validation.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: orchestrator
created: 2026-12-29T20:38:14Z

---

Der Mensch hat das TASK-63-Spec-Delta ausdrücklich freigegeben (Bestätigung via Workroot-Agent-Bus am 2026-12-29, 20:07 UTC). Es ist die Implementierungsgrundlage. Bestehende TASK-63-Lane/Worktree fortsetzen; vorhandene uncommittierte tests/e2e- und Spec-Dateien nicht überschreiben.

---

author: orchestrator
created: 2026-12-29T21:49:25Z

---

Validator-Nachweis 2026-12-29: .venv/bin/pytest tests/e2e/test_stack_playwright.py --collect-only -q endete mit Exit 2, null Tests; Importfehler Zeile 19: ModuleNotFoundError: No module named 'playwright'. Log: worktrees/task-63-restart-v2-compose-collector-e2e/tmp/validator-logs/task63-collect-20261229T224723-1701320.log. .venv/bin/python -m py_compile tests/e2e/test_stack_playwright.py endete mit Exit 0; /usr/bin/chromium-browser ist executable (Exit 0, nicht gestartet). Logs liegen unter dem TASK-63-Worktree/tmp/validator-logs/. Kein Stack/Container gestartet. Spec-Delta verlangt Playwright als Python-Dev-Abhängigkeit in Projektumgebung und uv.lock; daher E2E-Collection noch blockiert.

---

author: orchestrator
created: 2026-12-29T21:56:35Z

---

Doku-Konsistenzbefund: docs/abnahme.md:48-53 sagt, eine Playwright-Installation sei für E2E nicht nötig. Die freigegebene TASK-63-Spec-Delta verlangt dagegen das Python-Paket Playwright als Dev-Abhängigkeit in pyproject/uv.lock; nur Node/npm und Chromium-Download sind ausgeschlossen. Im TASK-63-Dokumentationsgate ist diese Formulierung zu korrigieren, ohne Playwright-Browser zu installieren.

---

author: orchestrator
created: 2026-12-29T21:56:57Z

---

Prover-Baseline aktualisiert: tests/e2e/test_stack_playwright.py prüft jetzt auch sichtbaren Bannertext Null ist als Divisor nicht erlaubt. (abgeleitet aus bestehender UI-Spezifikation und Unit-Test). .venv/bin/ruff check tests/e2e/test_stack_playwright.py Exit 0; .venv/bin/python -m py_compile tests/e2e/test_stack_playwright.py Exit 0. pytest collection bleibt Exit 2 wegen fehlendem Python-Modul playwright; kein E2E-Verhaltenslauf und kein Commit. Diese Datei bleibt Prover-Scope; Playwright ist laut Spec-Delta als dev dependency zu ergänzen.

---

author: orchestrator
created: 2026-12-29T22:05:30Z

---

Doku-Befund vor PR: docs/abnahme.md:60,68-70 nennt weiterhin http://localhost:8080 und Standardport 8080; das widerspricht dem freigegebenen TASK-63-Spec-Delta (einziger Host-Port https://localhost:8110, WEBUI_PORT Standard 8110). Außerdem sind docs/abnahme.md:81-93 E2E-Suite/Stacklauf als erfüllt angehakt, obwohl sie für TASK-63 noch nicht verifiziert sind. Dokumentations-Gate muss diese Aussagen mit implementiertem Stack und realem Nachweis konsistent machen.

---

author: orchestrator
created: 2026-12-29T22:06:21Z

---

Korrektur zur Doku-Einordnung: docs/abnahme.md:79-93 und 206-217 gehören laut Dokumentkopf zur historischen menschlichen TASK-26-Abnahme vom 2026-12-18; diese abgehakten Nachweise sind nicht als TASK-63-Ergebnis zu interpretieren und sollen nicht unmarkiert bzw. überschrieben werden. Der actionable Widerspruch für TASK-63 ist die aktuelle/generische Stack-Anleitung unter docs/abnahme.md:60,68-70 (HTTP/Standard 8080 gegenüber Spec-Delta HTTPS/WEBUI_PORT 8110). Das Dokumentations-Gate soll die historische TASK-26-Abnahme bewahren und die aktuelle TASK-63-Port-/Stack-Aussage klar abgrenzen bzw. angleichen.

---

author: prover
created: 2026-12-29T22:06:54Z

---

Playwright-E2E-RED vor Stack-Implementierung (von Prover gemeldet, Git-Commit fe14874 unabhängig im Worktree geprüft): /usr/bin/chromium-browser ausführbar; begrenzter localhost health curl auf https://localhost:8110/api/health Exit 7/HTTP 000 (connection refused). Nur Dummy SEED_ADMIN_PASSWORD=not-a-real-secret-for-red-test verwendet, kein lokales Secret gelesen. SEED_ADMIN_PASSWORD=not-a-real-secret-for-red-test .venv/bin/pytest tests/e2e/test_stack_playwright.py -q startete Chromium und endete Exit 1 bei net::ERR_CONNECTION_REFUSED auf https://localhost:8110/. Vollständiger Log: worktrees/task-63-restart-v2-compose-collector-e2e/tmp/validator-logs/task63-playwright-red.log. Kein Stack/Container gestartet, kein Browser-Download.

---

author: orchestrator
created: 2026-12-30T10:16:28Z

---

Validator-Nachweis 2026-12-30: TASK-63-Worktree `feature/TASK-63-restart-v2-compose-collector-e2e` ist sauber auf 3aa5608. Smith-Commit f38cca4 (`chore(deps): add Python Playwright for E2E`, Role: smith, Task: TASK-63) versioniert beide erforderlichen Dateien: `pyproject.toml:31-39` deklariert in `[dependency-groups].dev` `playwright>=1.66.1`; `uv.lock:565-571` pinnt `playwright` auf `1.66.1`. Read-only: `readlink -f .venv` und `readlink -f .venv/bin/pytest` verweisen beide auf `/home/sbrechmann/opencode/opencode-slim-test/Verteilter-Taschenrechner-Python/worktrees/task-63-restart-v2-compose-collector-e2e/.venv`; `.venv/bin/python` meldet denselben Worktree-Python, pytest 9.2.0 und playwright 1.66.1. `.venv/bin/pytest --collect-only -q tests/e2e/test_stack_playwright.py` lief aus diesem Worktree mit Exit 0 und sammelte 1 Test; Nachweis `worktrees/task-63-restart-v2-compose-collector-e2e/tmp/validator-logs/task63-playwright-collect-current.log`. Keine Tests ausgeführt, kein Stack/Browser gestartet, keine Prover-Testdateien geändert. Die früheren ModuleNotFoundError-Kommentare #2/#4 datieren vor dem Dependency-Commit f38cca4; Abnahmekriterien bleiben offen.

---

author: orchestrator
created: 2026-12-30T11:25:29Z

---

Gate-Status 2026-12-30: Spec-Delta-Freigabe ist in Kommentar #1 belegt. Die Implementierungsplan-Datei ist bei Commit 3aa5608 versioniert, aber eine menschliche Planfreigabe ist in den geprüften Task-/Bus-Aufzeichnungen nicht dokumentiert; Plan-Schritte 1–6 bleiben offen (siehe docs/superpowers/plans/2026-12-29-task-63-stack-e2e-implementation.md:38–83). Keine TASK-63-spezifische Sentinel-Ausnahmefreigabe gefunden; die Workroot-Nachricht .bus/inbox/opencode-slim-test/20261230T104909.025Z-Verteilter-Taschenrechner-Python-8864.json:9 nennt sie noch ungeklärt. Compose und die geplanten Stack-Up/Down/E2E-Skripte fehlen im Worktree. Deshalb kein Stack-/Browserlauf und keine Änderung am Worktree, Sentinel oder Berechtigungen. Q5 (Planfreigabe) und Q6 (exakter Sentinel-Status) sind als TASK-72/TASK-73 an Mensch gestellt.

---

author: validator
created: 2026-12-30T11:35:05Z

---

Validator focused RED baseline (non-vote). Branch: feature/TASK-63-restart-v2-compose-collector-e2e; HEAD: 3aa5608fcac53da74ed46c5f0b006b38ef04be34. Commands and results: `.venv/bin/pytest tests/unit/test_compose_topology.py -q` exit 1, 26 failed (missing podman-compose.yml); `.venv/bin/pytest tests/unit/test_otel_collector_config.py -q` exit 1, 19 failed (missing services/otel/otel-collector-config.yaml); `.venv/bin/pytest tests/unit/test_frontend_health_collector.py -q` exit 1, 7 failed (/api/health missing collector integration/fields); `.venv/bin/pytest tests/unit/test_stack_scripts.py -q` exit 1, 20 failed (expected stack scripts missing). Logs: tmp/validator-logs/test_compose_topology-20261230T123401126312097.log; tmp/validator-logs/test_otel_collector_config-20261230T123401630715611.log; tmp/validator-logs/test_frontend_health_collector-20261230T123401984491987.log; tmp/validator-logs/test_stack_scripts-20261230T123402260969885.log. No containers, stack, E2E, or browser were run. This is not final Test-Gate PASS.

---

author: validator
created: 2026-12-30T11:39:51Z

---

RED baseline (validator, not a Test-Gate vote): `.venv/bin/pytest tests/unit/test_frontend_token_api.py -q --tb=line -p no:cacheprovider` exited 1; 21 passed, 7 failed. All 7 failures are health tests that pass `mq_health_probe`; `create_frontend_app()` raised `TypeError: unexpected keyword argument mq_health_probe` (test helper line 150). Full log: `/home/sbrechmann/opencode/opencode-slim-test/Verteilter-Taschenrechner-Python/worktrees/task-63-restart-v2-compose-collector-e2e/tmp/validator-logs/task-63-red-20261230T123944-1048449.log

---
<!-- COMMENTS:END -->
