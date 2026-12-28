---
id: TASK-57
title: >-
  Restart v2: Backend-Datenbank (Migrationen, Pool, Repository) und
  MQ-Result-Publisher
status: To Do
assignee: []
created_date: '2026-12-28T16:21:02Z'
labels: []
dependencies:
  - TASK-56
references:
  - docs/architecture.md
  - docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md
  - docs/superpowers/specs/2026-12-15-auth-multiuser-design.md
  - docs/observability.md
priority: high
type: feature
ordinal: 218000
workflow_history:
  - at: '2026-12-28T16:21:02Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Backend-Inkrement 2 (abhaengig von TASK-56). Basis: docs/architecture.md (DB-Schema, Datenfluss, MQ), docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md (Redis Streams), docs/superpowers/specs/2026-12-15-auth-multiuser-design.md (Owner/Status), docs/observability.md (SQLCommenter traceparent), ADR-001 (Redis Streams). In einem Worktree/Branch per TDD: SQL-Migrationen unter services/db/migrations (calculations-Tabelle mit id, calculation_id UUID UNIQUE, operand_a/operand_b NUMERIC(24,10), operator, result NUMERIC(36,10), created_at, owner_sub, owner_name, status; CHECKs chk_no_div_zero und chk_calculations_status; Index (owner_sub, created_at DESC, id DESC)) gemaess Spezifikation; Migrations-Runner mit schema_migrations und Advisory-Lock; asyncpg-Pool inkl. Connection-Reset; CalculationRepository mit insert_calculation (INSERT ... RETURNING created_at, SQLCommenter-traceparent); ResultStreamPublisher (Key calc:result:<calculation_id>, XADD MAXLEN 1 + EXPIRE 60 in MULTI/EXEC-Pipeline, publish_success mit status ok, calculation_id, operand_a, operator, operand_b, result, created_at, traceparent; publish_error mit status error, error_code INTERNAL_ERROR, detail 'Berechnung fehlgeschlagen', traceparent). Abhaengigkeiten asyncpg/redis in pyproject.toml/uv.lock. Tests tests/unit/test_migrations.py, tests/unit/test_calculation_repository.py, tests/unit/test_result_publisher.py mit benannten Fakes. Out of scope: Backend-App/gRPC/Worker (TASK-58), Auth (TASK-59).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Unit-Tests fuer Migrationen, Repository und Result-Publisher an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert Migrationen, Runner, Repository und ResultStreamPublisher inkl. Abhaengigkeiten bis GREEN, ohne Prover-Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->
