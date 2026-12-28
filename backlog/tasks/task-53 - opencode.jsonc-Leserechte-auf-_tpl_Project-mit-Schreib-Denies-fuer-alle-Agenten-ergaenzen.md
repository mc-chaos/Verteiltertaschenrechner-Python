---
id: TASK-53
title: >-
  opencode.jsonc: Leserechte auf _tpl_Project mit Schreib-Denies fuer alle
  Agenten ergaenzen
status: Done
assignee: []
created_date: '2026-12-28T14:44:46Z'
updated_date: '2026-12-28T14:55:06Z'
field_updated_at:
  status: '2026-12-28T14:55:06.928Z'
  content: '2026-12-28T14:55:06.928Z'
labels: []
dependencies: []
priority: high
type: chore
ordinal: 214000
workflow_history:
  - at: '2026-12-28T14:44:46Z'
    status: In Progress
  - at: '2026-12-28T14:55:06Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-4; menschliche Freigabe der Permission-Muster liegt vor. In opencode.jsonc unter agents.<id>.permissions am ENDE jeder Agentenliste (letzte Regel gewinnt) fuer alle vorhandenen Agenten (inkl. documenter/chronicler) vier Regeln anhaengen: external_directory allow ~/opencode/opencode-slim-test/_tpl_Project/*; edit deny ~/opencode/opencode-slim-test/_tpl_Project/*; write deny ~/opencode/opencode-slim-test/_tpl_Project/*; apply_patch deny ~/opencode/opencode-slim-test/_tpl_Project/*. Nur dieses Projekt, _tpl_Project nicht anfassen; read-/Umgebungsdatei-Regeln und Shell-Regeln unveraendert. Reload-Gate beachten (keine Aussage zur Laufzeitverfuegbarkeit vor bestaetigtem Host-Reload).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Vier freigegebene Regeln am Ende jeder Agenten-Permissionsliste aller vorhandenen Agenten in opencode.jsonc angehaengt; read-/Umgebungsdatei- und Shell-Regeln unveraendert
- [x] #2 opencode.jsonc valide (JSONC/Doctor) und Gates gruen; Diff enthaelt nur die freigegebenen Regelergaenzungen
- [x] #3 Umsetzung per Worktree/Branch, PR/CI und Merge --no-ff; Sync 0/0 vor Beginn und Ende
- [x] #4 Rueckmeldung an Workroot mit PR/Merge, Sync 0/0, Beleg fuer Regelposition/Validierung und Reload-Gate-Hinweis
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Worktree/Branch feature/TASK-53-tpl-read anlegen. 2. Warden-Lane ergaenzt die vier Regeln am Ende aller Agenten-Permissionslisten (inkl. documenter/chronicler), JSONC validieren, doctor/Gates pruefen. 3. PR/CI/Merge, Worktree/Branch aufraeumen, Backlog Done, Sync 0/0, Workroot-Bericht.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umgesetzt in Commit 669e4f9; PR #27, Merge 1820bd7. In opencode.jsonc fuer alle 7 vorhandenen Agenten (judge, orchestrator, prover, smith, warden, documenter, chronicler) am Ende von agents.<id>.permissions je vier Regeln ergaenzt (external_directory allow; edit/write/apply_patch deny fuer ~/opencode/opencode-slim-test/_tpl_Project/*). Bestehende Regeln/Kommentare/$schema unveraendert; Diff nur opencode.jsonc +140/-0. Validierung: JSONC-Parsing gueltig (last4 je Agent exakt), doctor.sh 58 ok/0 Fehler, bats test_doctor_and_hooks 22/22 ok. Reload-Gate: Regeln erst nach bestaetigtem Host-Reload wirksam.
<!-- SECTION:NOTES:END -->
