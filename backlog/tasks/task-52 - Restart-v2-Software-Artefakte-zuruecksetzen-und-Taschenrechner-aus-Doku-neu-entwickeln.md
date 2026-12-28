---
id: TASK-52
title: >-
  Restart v2: Software-Artefakte zuruecksetzen und Taschenrechner aus Doku neu
  entwickeln
status: In Progress
assignee: []
created_date: '2026-12-28T14:44:42Z'
labels: []
dependencies: []
priority: high
type: feature
ordinal: 213000
workflow_history:
  - at: '2026-12-28T14:44:42Z'
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Neuer Testlauf / Restart v2). E2-Sync vor Beginn war erfuellt (main = origin/main = a58ab7c, 0/0). In einem neuen Branch nach Projektkonvention (feature/TASK-52-restart-v2) und Worktree alle Software-Artefakte des bisherigen Taschenrechners loeschen (Code/Services, softwarebezogene Tests, Build-/Stack-Artefakte), sodass Projekt-Dokumentation, ADRs/PDRs, README, AGENTS.md, Workflow-/Pipeline-Vorgaben und Backlog-Basis erhalten bleiben; _tpl_Project und Workroot nicht anfassen. Danach Entwicklung des Taschenrechners auf Basis der vorhandenen Dokumentation neu starten und Workflow/Rollen/Pipeline einhalten (Backlog-First, Worktrees, TDD, Gates, PR/CI, Merge). Zwischenstaende und Abschluss mit Belegen an Workroot melden.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 E2-Sync vor Beginn 0/0 geprueft; Branch nach Projektkonvention und isolierter Worktree angelegt
- [ ] #2 Software-Artefakte des Taschenrechners entfernt; Doku, ADRs, PDRs, README, AGENTS.md, Workflow-/Pipeline-Vorgaben und Backlog-Basis erhalten; _tpl_Project/Workroot unberuehrt
- [ ] #3 Gate- und Workflow-Infrastruktur nach dem Reset funktionsfaehig (Gates gruen bzw. dokumentiert angepasst)
- [ ] #4 Neuentwicklung aus den vorhandenen Spezifikationen gestartet: lauffaehiger Taschenrechner-Kern mit Tests und Doku gemaess Spezifikation
- [ ] #5 Integration per PR/CI und Merge, Sync 0/0 am Ende, Backlog-Status gepflegt und Bericht an Workroot
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
Phase 1: Reset-Branch/Worktree, Bestandsanalyse und Klassifikation, Software-Artefakte loeschen, Doku-/Gate-Infrastruktur anpassen, PR/Merge. Phase 2: Spezifikationen sichten, Backlog-Tasks fuer Neuentwicklung anlegen, TDD-Neuaufbau (Domain/CalcOps, Backend/gRPC, Frontend/WebUI, Auth, Observability/Stack) mit Worktrees, Gates, PR/Merge; Zwischenmeldung an Workroot.
<!-- SECTION:PLAN:END -->
