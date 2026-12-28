---
id: TASK-56
title: 'Restart v2: Shared-Modelle und gRPC-Proto-Vertrag gemaess ADR-013'
status: Done
assignee: []
created_date: '2026-12-28T16:20:57Z'
updated_date: '2026-12-28T16:45:45Z'
field_updated_at:
  status: '2026-12-28T16:45:45.761Z'
  content: '2026-12-28T16:45:45.761Z'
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
  - at: '2026-12-28T16:45:45Z'
    from: To Do
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Backend-Inkrement 1 nach TASK-54/TASK-55. Basis: docs/adr/ADR-013-grpc-statt-soap.md, docs/architecture.md (Abschnitt gRPC, Fehlerhuelle), docs/SPECS.md, docs/principles.md, docs/superpowers/specs/2026-12-09-calcops-design.md Abschnitt 4.3. In einem Worktree/Branch per TDD: services/shared/proto/calculator.proto (package calculator, service CalculatorService, RPC SubmitCalculation; Request calculation_id, operand_a, operator, operand_b als string; Response calculation_id, status; status accepted) inkl. eingecheckter generierter Stubs (grpcio/protobuf Laufzeit, grpcio-tools dev, pyproject/uv.lock); services/shared/models.py mit Pydantic-Modell SubmitCalculationCommand (calculation_id UUID, Operator-Whitelist, Operanden via parse_operand aus services/shared/decimal_math.py, Division durch 0 verboten, deutsche Fehlermeldungen; owner-Felder nicht vom Client). Tests: tests/unit/test_shared_models.py, tests/unit/test_calculator_proto.py. Out of scope: Backend-App/gRPC-Server (TASK-58), DB/MQ (TASK-57), Auth/JWKS (TASK-59).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prover legt zuerst Unit-Tests fuer Modelle und Proto-Vertrag an; RED-Nachweis vor Implementierung versioniert
- [x] #2 Smith implementiert Proto, Stubs und SubmitCalculationCommand inkl. Abhaengigkeiten bis GREEN, ohne Prover-Tests zu veraendern
- [x] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [x] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umgesetzt in Commits 2e7802e (Smith: Proto calculator.proto + generierte Stubs calculator_pb2.py/calculator_pb2_grpc.py, Geruest services/shared/models.py, pyproject.toml/uv.lock: grpcio, protobuf, pydantic Laufzeit, grpcio-tools dev, ruff/pyright-Ausschluss nur fuer generierte Stubs), 0562068 (Prover: 48 Tests tests/unit/test_shared_models.py 36 + tests/unit/test_calculator_proto.py 12), d6e15a4 (Governance: RED-Nachweis docs/nachweise/task-56-red.txt, 36 failed/12 passed gegen 0562068), ad8b271 (Smith: SubmitCalculationCommand Implementierung), 32817ea (Governance: CHANGELOG/README); PR #37, Merge cb4cc40. Umfang: UUID/Operanden via parse_operand/Operator-Whitelist/Division-durch-0 (inkl. -0.0), frozen/extra forbid; Proto calculator.CalculatorService/SubmitCalculation mit String-Feldern. Gesamt 187 passed; unabhaengige Validierung 13/13 Gates Exit 0 (pytest 187, ruff/format, pyright 0, shellcheck, taplo, yamllint, bats 22, check-docs --strict 579, skills-review --strict 84, doctor 54 ok/0 Fehler, uv lock --check, git diff --check). Sync 0/0.
<!-- SECTION:NOTES:END -->
