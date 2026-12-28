---
id: TASK-56
title: 'Restart v2: Shared-Modelle und gRPC-Proto-Vertrag gemaess ADR-013'
status: To Do
assignee: []
created_date: '2026-12-28T16:20:57Z'
labels: []
dependencies: []
references:
  - docs/adr/ADR-013-grpc-statt-soap.md
  - docs/architecture.md
  - docs/SPECS.md
  - docs/principles.md
priority: high
type: feature
ordinal: 217000
workflow_history:
  - at: '2026-12-28T16:20:57Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Backend-Inkrement 1 nach TASK-54/TASK-55. Basis: docs/adr/ADR-013-grpc-statt-soap.md, docs/architecture.md (Abschnitt gRPC, Fehlerhuelle), docs/SPECS.md, docs/principles.md, docs/superpowers/specs/2026-12-09-calcops-design.md Abschnitt 4.3. In einem Worktree/Branch per TDD: services/shared/proto/calculator.proto (package calculator, service CalculatorService, RPC SubmitCalculation; Request calculation_id, operand_a, operator, operand_b als string; Response calculation_id, status; status accepted) inkl. eingecheckter generierter Stubs (grpcio/protobuf Laufzeit, grpcio-tools dev, pyproject/uv.lock); services/shared/models.py mit Pydantic-Modell SubmitCalculationCommand (calculation_id UUID, Operator-Whitelist, Operanden via parse_operand aus services/shared/decimal_math.py, Division durch 0 verboten, deutsche Fehlermeldungen; owner-Felder nicht vom Client). Tests: tests/unit/test_shared_models.py, tests/unit/test_calculator_proto.py. Out of scope: Backend-App/gRPC-Server (TASK-58), DB/MQ (TASK-57), Auth/JWKS (TASK-59).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Unit-Tests fuer Modelle und Proto-Vertrag an; RED-Nachweis vor Implementierung versioniert
- [ ] #2 Smith implementiert Proto, Stubs und SubmitCalculationCommand inkl. Abhaengigkeiten bis GREEN, ohne Prover-Tests zu veraendern
- [ ] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [ ] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->
