---
id: TASK-74
title: '[Q7] TASK-68.2.1: AC2 als Vorab-Gate prüfbar machen?'
status: To Do
assignee:
  - Mensch
created_date: '2026-12-30T11:30:25Z'
labels: []
dependencies: []
priority: high
type: task
ordinal: 247000
workflow_history:
  - at: '2026-12-30T11:30:25Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Judge-Gate für TASK-68.2.1 ist FAIL (Kommentar #3, 2026-12-30), F1: AC #2 verlangt, dass der Changelog-Governance-PR bereits gemergt ist, bevor der separate Config-PR kommt. Zugleich verlangt die Gate-Kette, dass Test/Judge/Devil/Review/Dokumentation vor dem Merge PASS sind; ein PASS ist nach Judge-Kommentar #3 nicht möglich, solange der Merge noch aussteht. Ein Merge ohne alle Gates wäre unzulässig. Die akzeptierte decision-1 verlangt weiterhin einen separaten Changelog-only-Governance-PR vor jedem Config-PR. Q7: Darf AC #2 über die Backlog-CLI so präzisiert werden, dass vor Merge prüfbar ist: dieser PR basiert auf aktuellem main, ändert ausschließlich CHANGELOG.md und es existiert kein Config-PR/-Branch; die Pflicht, den Changelog-PR vor dem separaten Config-PR zu mergen, bleibt als Integrationsbedingung und wird bei Taskabschluss nachgewiesen? Oder soll TASK-68.2.1 bis zu einer anderen, ausdrücklich festgelegten Gate-Lösung blockiert bleiben? Bis zur Antwort kein AC-Edit, kein Merge und kein Config-Start.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Mensch beantwortet Q7: vorgeschlagene Präzisierung von AC #2 oder Task bis zu anderer Gate-Lösung blockieren.
- [ ] #2 Die Entscheidung wird in TASK-68.2.1 vermerkt; bis dahin bleiben Diff und Merge-Status unverändert.
- [ ] #3 Dieser Frage-Task wird nach der Antwort geschlossen.
<!-- AC:END -->
