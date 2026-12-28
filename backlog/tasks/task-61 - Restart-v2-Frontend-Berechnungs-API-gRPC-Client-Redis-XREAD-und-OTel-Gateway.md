---
id: TASK-61
title: >-
  Restart v2: Frontend Berechnungs-API, gRPC-Client, Redis-XREAD und
  OTel-Gateway
status: To Do
assignee: []
created_date: '2026-12-28T20:10:13Z'
labels: []
dependencies:
  - TASK-60
references:
  - docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md
  - docs/auth.md
  - docs/architecture.md
priority: high
type: feature
ordinal: 222000
workflow_history:
  - at: '2026-12-28T20:10:13Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Frontend-Inkrement 2 (abhaengig von TASK-60). Basis: Spezifikationen unter docs/superpowers/specs/, docs/architecture.md, docs/auth.md. In einem Worktree/Branch per TDD: POST /api/calculate (Session+CSRF, Eigentuemer aus Session, gRPC SubmitCalculation an backend mit Bearer aud=backend, Ergebnisabholung ueber Redis XREAD), GET /api/history (Rollen-Leseregel user/admin, fremde/verborgene Eintraege 404), GET /api/results/{id}, Backend-Fehlerabbildung (422, 503 mit Retry-After, 401/403), OTel-Gateway (/otel/v1/traces, /otel/v1/metrics, /otel/v1/logs nur mit Session, Weiterleitung mit aud=otlp-collector-Token, andere /otel/-Pfade 404), Client-Adresse ueber vertrauenswuerdigen Proxy-Header, strukturiertes Logging/OTel. Out of scope: Auth-BFF (TASK-60), WebUI/Nginx (TASK-62), Compose/Collector/E2E (TASK-63).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Unit-Tests fuer Calculate/History/Results/Fehlerabbildung/XREAD/OTel-Gateway an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert Frontend-Berechnungs-API, gRPC-Client, Redis-Anbindung und OTel-Gateway bis GREEN, ohne Prover-Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->
