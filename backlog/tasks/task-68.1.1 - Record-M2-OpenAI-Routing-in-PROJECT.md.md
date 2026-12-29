---
id: TASK-68.1.1
title: Record M2 OpenAI Routing in PROJECT.md
status: In Progress
assignee:
  - '@chronicler'
created_date: '2026-12-29T21:44:11Z'
updated_date: '2026-12-29T22:03:16Z'
field_updated_at:
  status: '2026-12-29T21:47:41.451Z'
  content: '2026-12-29T22:03:16.154Z'
labels: []
milestone: m-2
dependencies:
  - TASK-68.3.1
references:
  - docs/PROJECT.md
decisions:
  - decision-1
parent_task_id: TASK-68.1
type: docs
ordinal: 239000
workflow_history:
  - at: '2026-12-29T21:44:11Z'
    status: To Do
  - at: '2026-12-29T21:47:41Z'
    from: To Do
    status: In Progress
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Aktualisiere PROJECT.md gemäß accepted decision-1: M2 ist OpenAI Routing als ausdrücklich autorisierte Baseline-Ausnahme. Halte die Projektübersicht konsistent mit dem Backlog; M3–M9 bleiben unverändert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 PROJECT.md beschreibt M2 OpenAI Routing und die Baseline-Ausnahme konsistent mit dem Backlog; M3–M9 sind unverändert.
- [ ] #2 Die Änderung betrifft weder CHANGELOG.md noch .opencode/.
<!-- AC:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: validator
created: 2026-12-29T21:49:54Z

---

Test-Gate: PASS — bash scripts/check-docs.sh --strict: Exit 0 (584 Links und Anker); git diff --check: Exit 0; git diff --name-only zeigt ausschließlich docs/PROJECT.md. Abnahmepunkte zu M2 decision-1/m-2, unverändertem M3–M9 und unveränderten CHANGELOG/.opencode bestätigt.

---

author: judge
created: 2026-12-29T21:50:54Z

---

Judge-Gate: PASS

Prüfer: GPT-6.1 Terra (judge), 2026-12-29.

AC 1: erfüllt. worktrees/task-68-1-1-project-m2-routing/docs/PROJECT.md:36-41 beschreibt M2 OpenAI Routing als autorisierte Baseline-Ausnahme und unverändertes M3–M9; backlog/decisions/TASK-7-OpenAI-Routing-als-M2-Baseline-Ausnahme.md:2-5,15-22 und backlog/milestones/m-2 - m2-openai-routing.md:2-8 bestätigen Entscheidung und Backlog-Konsistenz. Test-Gate im Task, Zeile 51, bestätigt unverändertes M3–M9.

AC 2: erfüllt. Test-Gate im Task, Zeile 51: git diff --name-only zeigt ausschließlich docs/PROJECT.md; damit keine Änderung an CHANGELOG.md oder .opencode/.

Vorheriges Test-Gate: PASS ohne offene Auflagen (Task, Zeilen 45-51); check-docs --strict Exit 0 mit 584 Links und Ankern, git diff --check Exit 0. Log: worktrees/task-68-1-1-project-m2-routing/tmp/validator-TASK-68.1.1-check-docs-20261229-224829.log. Dokumentation wurde im Task aktualisiert; keine neuen TODOs in PROJECT.md. Keine Befunde oder offenen Auflagen. Merge erst nach den weiteren grünen Gates.

---

author: judge
created: 2026-12-29T21:55:44Z

---

Judge-Gate: FAIL — F1: Der Milestone m-2 nennt Planning-Gate-Status: PENDING ohne historische Kennzeichnung, während TASK-68.3.1 Planning-Gate: PASS dokumentiert. PROJECT.md selbst behauptet keinen Gate-Status. Die CLI-Hilfe bietet keinen Milestone-Description-Update-Befehl; kein unterstützter Updateweg ist derzeit belegt.

---

author: orchestrator
created: 2026-12-29T22:03:16Z

---

Council-Q1-Prozesshinweis: Um 22:02 UTC wurde versehentlich ein zweiter Rundruf mit derselben Frage-ID versandt, obwohl pro Frage-ID nur ein Rundruf vorgesehen ist. Es folgen keine weiteren Rundrufe; Auswertung erfolgt anhand fristgerechter Voten nach 15 Minuten ab dem letzten Rundruf. Diese Abweichung wird hier transparent festgehalten.

---
<!-- COMMENTS:END -->
