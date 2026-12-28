---
id: TASK-54
title: >-
  Restart v2: Decimal-Kern und CalcOps-Service aus Spezifikation neu
  implementieren
status: In Progress
assignee: []
created_date: '2026-12-28T15:00:21Z'
labels: []
dependencies: []
references:
  - docs/principles.md
  - docs/superpowers/specs/2026-12-09-calcops-design.md
  - docs/SPECS.md
priority: high
type: feature
ordinal: 215000
workflow_history:
  - at: '2026-12-28T15:00:21Z'
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2, Phase 2 nach Reset (TASK-52/PR #29, Merge 77de3ea): Neuentwicklung aus den vorhandenen Spezifikationen starten. Basis: docs/principles.md (Fachliche Vertraege) und docs/superpowers/specs/2026-12-09-calcops-design.md sowie docs/SPECS.md (geltender Rahmen mit ADR-013 gRPC, ADR-001 Redis Streams). In einem Worktree/Branch per TDD: services/shared mit Decimal-Kern (parse_operand/Operandenvalidierung, endliche Dezimalzahlen in [-1e12,1e12], max. 10 Nachkommastellen, Ablehnung von NaN/Inf/Bereichsueberschreitung, + - * / mit Decimal, Quantisierung max. 10 Nachkommastellen ROUND_HALF_UP, Festkomma ohne nachgestellte Nullen/wissenschaftliche Notation, -0->0, Null-Regel nur Division durch 0 verboten) sowie calcops-Service (vier Operatoren ueber CALC_OPERATOR, POST /compute, GET /healthz, Fehlercodes 422 INVALID_INPUT/DIVISION_BY_ZERO, 400/404/405, deutsche Meldungen, OTel-Span/Metriken soweit Spezifikation) aufbauen. Abhaengigkeiten in pyproject.toml/uv.lock ergaenzen; Doku/CHANGELOG nachziehen; alle Gates gruen; unabhaengige Validierung; PR/CI/Merge.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Prover legt zuerst Tests fuer Decimal-Vertrag und CalcOps-API gemaess Spezifikation an; RED-Nachweis vor Implementierung dokumentiert
- [ ] #2 Smith implementiert services/shared Decimal-Kern und services/calcops bis GREEN, ohne die Prover-Tests zu veraendern
- [ ] #3 pyproject.toml/uv.lock mit benoetigten Laufzeit-/Testabhaengigkeiten aktualisiert; Doku/CHANGELOG nachgezogen
- [ ] #4 Alle Pflichtgates (u. a. pytest, ruff/format, pyright 0, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh) gruen
- [ ] #5 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status und Workroot-Zwischenmeldung
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Worktree feature/TASK-54-restart-calc-core. 2. Smith: Abhaengigkeiten + typisiertes Modulgeruest (RED-faehig) gemaess Spec. 3. Prover: Tests (RED) fuer Decimal-Kern und CalcOps-API. 4. Smith: Implementierung bis GREEN. 5. Governance: CHANGELOG/Doku-Hinweis. 6. Validator: alle Gates. 7. PR/CI/Merge, Worktree/Branch aufraeumen, Backlog pflegen, Workroot melden.
<!-- SECTION:PLAN:END -->
