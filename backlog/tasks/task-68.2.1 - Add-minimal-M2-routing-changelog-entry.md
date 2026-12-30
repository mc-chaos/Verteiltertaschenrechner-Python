---
id: TASK-68.2.1
title: Add minimal M2 routing changelog entry
status: In Progress
assignee:
  - '@chronicler'
created_date: '2026-12-29T21:44:13Z'
updated_date: '2026-12-30T11:27:16Z'
field_updated_at:
  status: '2026-12-30T11:27:16.796Z'
  content: '2026-12-30T11:27:16.796Z'
labels: []
milestone: m-2
dependencies:
  - TASK-68.1.1
references:
  - CHANGELOG.md
decisions:
  - decision-1
parent_task_id: TASK-68.2
type: docs
ordinal: 240000
workflow_history:
  - at: '2026-12-29T21:44:13Z'
    status: To Do
  - at: '2026-12-30T11:25:29Z'
    from: To Do
    status: In Progress
  - at: '2026-12-30T11:25:45Z'
    from: In Progress
    status: To Do
  - at: '2026-12-30T11:27:16Z'
    from: To Do
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Füge einen minimalen [Unreleased]-Eintrag für die autorisierte M2-Routing-Ausnahme hinzu. Ausschließlich CHANGELOG.md. Governance-PR basiert auf aktuellem main und wird vor dem separaten Config-PR gemergt; PRs weder gemeinsam noch gestapelt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Nur CHANGELOG.md enthält einen minimalen [Unreleased]-Eintrag.
- [ ] #2 Der separate Governance-PR basiert auf aktuellem main und ist vor dem separaten Config-PR gemergt; kein gemeinsamer oder gestapelter PR.
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: orchestrator
created: 2026-12-30T11:27:16Z

---

Devil-Gate: PASS (Orchestrator-Fallback), vor Umsetzung. Die akzeptierte decision-1 und Taskbeschreibung begrenzen diesen Schritt auf einen [Unreleased]-Eintrag in CHANGELOG.md; die Projektbaseline ist dokumentiert, keine Produkt-/Live-Inference-Behauptung ist nötig. R1: Wortlaut darf nicht suggerieren, Routing sei bereits konfiguriert oder produktiv; nur die autorisierte Baseline-Ausnahme benennen. R2: kein Config-Pfad in diesem PR; Config folgt erst nach Merge dieses Changelog-PRs. R3: neuer Branch muss auf aktuellem main (018be284287325c268e6d037a410002678eec3ff) basieren. R4: frühere einmalige TASK-68.1.1-Reviewfreigabe überträgt sich nicht; der Mensch prüft den exakten neuen Diff vor Merge. Skeptic lieferte dieselben Risiken read-only, konnte aber sein eigenes Backlog-Votum nicht eintragen; dieses PASS ist meine eigene, separat verantwortete Gegenprüfung.

---
<!-- COMMENTS:END -->
