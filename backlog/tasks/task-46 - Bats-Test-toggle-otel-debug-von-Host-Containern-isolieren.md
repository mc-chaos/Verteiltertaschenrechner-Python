---
id: TASK-46
title: Bats-Test toggle-otel-debug von Host-Containern isolieren
status: Done
assignee: []
created_date: '2026-12-28T11:49:36Z'
updated_date: '2026-12-28T11:58:56Z'
field_updated_at:
  status: '2026-12-28T11:58:56.179Z'
  content: '2026-12-28T11:58:56.179Z'
labels:
  - tests
  - bats
dependencies: []
ordinal: 207000
workflow_history:
  - at: '2026-12-28T11:49:36Z'
    status: To Do
  - at: '2026-12-28T11:49:40Z'
    from: To Do
    status: In Progress
  - at: '2026-12-28T11:58:56Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der Bats-Test 15 ruft scripts/toggle-otel-debug.sh mit echtem podman auf. Laeuft auf dem Host irgendein otel-collector-Container (auch aus einem anderen Projekt oder ein alter Stack), versucht der Test podman exec gegen diesen Container und schlaegt fehl (Config-Pfad im Container fehlt). Der Test muss hermetisch sein: podman wird im PATH gefaked, der Reload-Pfad mit gefaktem Container explizit getestet, und die Collector-Config wird bei Fehlschlag wiederhergestellt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Test 15 laeuft deterministisch gruen unabhaengig von laufenden Host-Containern (Fake-podman liefert leere Containerliste)
- [x] #2 Neuer Test prueft bei gefaktem laufendem Container die Aufrufe podman exec mit validate und podman kill --signal=HUP ohne echten Container
- [x] #3 Bei einem Fehlschlag bleibt services/otel/otel-collector-config.yaml unveraendert
- [x] #4 bats tests/unit/test_doctor_and_hooks.bats ist komplett gruen
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Fake-podman-Helfer in tests/unit/test_doctor_and_hooks.bats: ps liefert konfigurierbaren Container, exec/kill protokollieren. 2. Test 15 mit leerer Containerliste ausfuehren (kein Reload). 3. Neuer Test fuer den Reload-Pfad mit gefaktem Container (exec validate und kill --signal=HUP). 4. Backup/teardown stellt services/otel/otel-collector-config.yaml bei Fehlschlag wieder her. 5. bats tests/unit/test_doctor_and_hooks.bats gruen, dann Merge.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umsetzung: Fake-podman-Helfer in tests/unit/test_doctor_and_hooks.bats; Test 15 hermetisch (leere Containerliste, kein exec/kill); neuer Reload-Test mit gefaktem Container prueft ps/exec validate/kill --signal=HUP (exec vor kill); teardown stellt services/otel/otel-collector-config.yaml bei Fehlschlag wieder her. Gates: bats 22/22, pytest tests/unit 703 passed im Task-Worktree, ruff, pyright 0, shellcheck, taplo, yamllint, doctor gruen. Commits 825dc3b (Test), Merge 757a4b5.
<!-- SECTION:NOTES:END -->
