---
id: TASK-24
title: 'README-Schnellstart: git init und backlog init vor den Hooks'
status: In Progress
assignee: []
created_date: '2026-12-15 17:32'
updated_date: '2026-12-15 17:32'
labels: []
dependencies: []
ordinal: 34000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der Schnellstart der README nennt in Schritt 2 nur die Hook-Installation. Fuer ein frisches Arbeitsverzeichnis muessen zuerst das Git-Repository und die Aufgabenverwaltung initialisiert werden, weil die Hooks in .git/hooks installiert werden und backlog seine Konfiguration unter backlog/ ablegt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Schritt 2 der README enthaelt git init, backlog init und danach bash .githooks/autohook.sh install in dieser Reihenfolge
- [ ] #2 Die Reihenfolge ist begruendet: Repository, Aufgabenverwaltung, Hooks
- [ ] #3 Der uebrige Schnellstart bleibt inhaltlich unveraendert
<!-- AC:END -->
