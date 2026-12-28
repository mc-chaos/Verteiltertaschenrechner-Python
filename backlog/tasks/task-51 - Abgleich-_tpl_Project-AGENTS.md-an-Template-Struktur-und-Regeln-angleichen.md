---
id: TASK-51
title: 'Abgleich _tpl_Project: AGENTS.md an Template-Struktur und Regeln angleichen'
status: To Do
assignee: []
created_date: '2026-12-28T12:22:44Z'
labels: []
dependencies: []
priority: high
type: docs
ordinal: 212000
workflow_history:
  - at: '2026-12-28T12:22:44Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
AGENTS.md hat 100 Zeilen, das Template 568 (Abschnitte 0 bis 6 plus Referenzen). Es fehlen viele Template-Regeln: Abschnitt 0 Orchestrator-Grenzen/Schreibhoheit und Backlog-CLI-Recht im Detail, Sicherheit, Ablage von Agents und Agent Skills, Sprache und Dokumentation, Qualitaet und Task-Management inkl. Spec vor Code, Definition of Done, Gate-Kette (Test, Judge, Devil, Review, Dokumentation, Merge), Council-Ablauf (Ticket, Rundruf, Frist, Auswertung, Ablage), Mensch-Assignee fuer Fragen, Klaerungspflicht vor dem Projektstart, GitHub-Repo-Einrichtung (delete_branch_on_merge, Wiki aus, Beschreibung, Topics), Freigabe von Rollen- und Berechtigungserweiterungen, X-Forwarded-For. Ausserdem widerspricht die Aussage 'veroeffentlicht wird ausschliesslich main per bewusstem Push auf Anweisung des Menschen' dem E2-Beschluss; TASK-47 deckt Sync/Push-Hook ab, die AGENTS-Anpassung muss dazu passen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 AGENTS.md folgt der Template-Struktur (Abschnitte 0 bis 6 plus Referenzen) oder weicht begruendet ab
- [ ] #2 fehlende Regeltexte aus dem Template uebernommen und an Python angepasst
- [ ] #3 Widerspruch zur E2-Push-Regel beseitigt, mit TASK-47 abgestimmt
- [ ] #4 CHANGELOG aktualisiert, Doku-Gates gruen
<!-- AC:END -->
