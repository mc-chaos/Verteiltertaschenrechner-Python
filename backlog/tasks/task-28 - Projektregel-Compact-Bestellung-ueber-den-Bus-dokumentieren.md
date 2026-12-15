---
id: TASK-28
title: 'Projektregel: Compact-Bestellung ueber den Bus dokumentieren'
status: In Progress
assignee: []
created_date: '2026-12-15 18:22'
updated_date: '2026-12-15 18:22'
labels: []
dependencies: []
ordinal: 58000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Die Moeglichkeit, bei wachsendem Kontext ein /compact ueber den Agent-Bus zu bestellen, soll dauerhaft in AGENTS.md stehen, damit sie nicht vergessen wird. Der Workroot hat das verbindliche Format bestaetigt: Task-Nachricht an opencode-slim-test, Betreff beginnt mit 'Bestellung: /compact', refs.project mit der eigenen Projekt-ID.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 AGENTS.md nennt das verbindliche Format der /compact-Bestellung
- [ ] #2 Die Regel steht im Abschnitt 'Nicht verhandelbare Regeln' direkt nach der Bus-Kommunikation
- [ ] #3 Die Regel beschreibt, dass die Antwort nur ein Event ist und completed gesendet, nicht ausgefuehrt bedeutet
<!-- AC:END -->
