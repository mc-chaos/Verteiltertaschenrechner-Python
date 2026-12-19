---
id: TASK-33.2
title: 'S3: Bash-Blacklist durch Default-Deny mit Allowlist ersetzen'
status: In Progress
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 14:41'
labels:
  - sicherheit
  - agenten
dependencies: []
parent_task_id: TASK-33
ordinal: 86000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Die Rollen-Schreibhoheit wird ueber edit/write erzwungen, aber bash erlaubt fast alles; Deny-Muster wie git commit sind per git -C oder Skript umgehbar.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Bash ist fuer Rollen default-deny mit expliziter Allowlist oder ganz gesperrt
- [ ] #2 Die Rollen-Schreibhoheit ist auch ueber Bash nachweislich nicht umgehbar
- [ ] #3 Die betroffenen RollenTests sind gruen
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Schritt 2 begonnen: judge ist default-deny mit Allowlist (Gate-Lauf auf TASK-34.12 PASS). Befund dokumentiert: Ketten nur segmentweise erlaubt; git branch bewusst gesperrt, git rev-parse als Lesealternative. Als Naechstes prover, dann smith, zuletzt warden. Uncommitted: review/judge/task-34.12.md bleibt als Nachweis liegen (nicht stagen).
<!-- SECTION:NOTES:END -->
