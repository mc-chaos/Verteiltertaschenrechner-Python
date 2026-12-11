---
id: TASK-22
title: 'Schreibhoheit: Rollen-Trailer und Pfadpruefung im commit-msg-Hook'
status: In Progress
assignee: []
created_date: '2026-12-11 06:34'
updated_date: '2026-12-11 06:34'
labels: []
dependencies: []
ordinal: 32000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der commit-msg-Hook 060-role-write-scope erzwingt ab Projektstart einen Role:-Trailer in jeder Commit-Nachricht und prueft die gestagten Pfade gegen die Schreibhoheit der Rolle. Die verbindliche Rollentabelle steht in docs/workflow.md Abschnitt 7. Der Hook ist vor dem Commit bereits wirksam, weil der Autohook-Dispatcher alle ausfuehrbaren Skripte im commit-msg-Verzeichnis zur Laufzeit ausfuehrt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ein Nicht-Merge-Commit ohne Role:-Trailer wird abgelehnt, solange backlog/ existiert
- [ ] #2 Merge-Commits sind von der Rollen- und Pfadpruefung ausgenommen
- [ ] #3 Gestagte Pfade ausserhalb der Schreibhoheit der Rolle werden mit einer Liste abgelehnt
- [ ] #4 Unbekannte Rollen werden abgelehnt
- [ ] #5 Die Pfadlisten im Hook stimmen mit docs/workflow.md Abschnitt 7 ueberein
- [ ] #6 Der Hook besteht shellcheck und die bestehenden Bats-Tests bleiben gruen
<!-- AC:END -->
