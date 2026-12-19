---
id: TASK-33.2
title: 'S3: Bash-Blacklist durch Default-Deny mit Allowlist ersetzen'
status: In Progress
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 21:46'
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
Schritt 2 vorerst zurueckgenommen: die A-Struktur (Default-Deny + Allowlist) sperrte in Subagenten-Sitzungen ALLE Shell-Kommandos (auch git status, pytest, shellcheck); B-Modus funktioniert (warden-Probe 4/4 Exit 0). Orchestrator-A funktioniert in der Hauptsitzung (git status erlaubt, ls verweigert). Naechster Schritt: nach Host-Neustart erneut pruefen, ob A in Subagenten greift.
<!-- SECTION:NOTES:END -->
