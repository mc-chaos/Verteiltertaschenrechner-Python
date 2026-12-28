---
id: TASK-63
title: 'Restart v2: Compose-Stack, Container, OTel-Collector und E2E-Abnahme'
status: To Do
assignee: []
created_date: '2026-12-28T20:10:21Z'
labels: []
dependencies:
  - TASK-62
references:
  - docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md
  - docs/observability.md
  - docs/security.md
priority: high
type: feature
ordinal: 224000
workflow_history:
  - at: '2026-12-28T20:10:21Z'
    status: To Do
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
