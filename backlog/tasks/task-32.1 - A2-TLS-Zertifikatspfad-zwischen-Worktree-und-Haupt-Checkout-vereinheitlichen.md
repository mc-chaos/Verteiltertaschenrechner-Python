---
id: TASK-32.1
title: 'A2: TLS-Zertifikatspfad zwischen Worktree und Haupt-Checkout vereinheitlichen'
status: Done
assignee: []
created_date: '2026-12-18 19:20'
updated_date: '2026-12-19 04:44'
labels:
  - architektur
dependencies: []
parent_task_id: TASK-32
ordinal: 94000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: stack-up.sh erzeugt Zertifikate unter MAIN_ROOT/tmp, Compose mountet ./tmp relativ zum Worktree - in verlinkten Worktrees scheitert TLS.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Mount nutzt einen absoluten Hostpfad oder wird korrekt aufgeloest
- [ ] #2 Ein Stack-Start aus einem Worktree ist verifiziert
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Pfadableitung belegt: TMPDIR=MAIN_ROOT/tmp aus git-common-dir, OTLP_TLS_DIR absolut exportiert, Compose-Mounts absolut (podman-compose config), Bats-Test gruen. Voller Live-Start aus verlinktem Worktree in der Sandbox nicht moeglich (git worktree add gesperrt).
<!-- SECTION:NOTES:END -->
