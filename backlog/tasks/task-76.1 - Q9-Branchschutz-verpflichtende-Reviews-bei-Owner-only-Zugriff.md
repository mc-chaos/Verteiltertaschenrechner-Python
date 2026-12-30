---
id: TASK-76.1
title: '[Q9] Branchschutz: verpflichtende Reviews bei Owner-only Zugriff?'
status: To Do
assignee:
  - Mensch
created_date: '2026-12-30T11:43:57Z'
labels: []
dependencies: []
parent_task_id: TASK-76
priority: high
type: task
ordinal: 250000
workflow_history:
  - at: '2026-12-30T11:43:58Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Befund F1 aus RUND-2026-12-30-GH-CHECK am 2026-12-30: GitHub meldet für main Branch-Protection mit Admin-Enforcement, erforderlichen Statuschecks (Analyze (python), Dependency Review, CodeQL), Force-Push/Löschen blockiert und Conversation Resolution aktiv; required approving review count ist jedoch 0. Die Repo-Dokumentation docs/quality.md:161-165 stuft fehlende Required Approvals als hoch ein und Zeilen 189-191 hält Änderungen an Branch-Schutz-Einstellungen beim Menschen. Read-only Collaborator-Abfrage ergab null weitere Personen mit push/admin neben Owner; Team-Abfrage ist HTTP 404 nicht zugänglich. Q9: Soll ein zusätzlicher vertrauenswürdiger Reviewer mit passender Berechtigung benannt/eingeladen und anschließend mindestens ein Approval in Branch Protection erzwungen werden, oder bleibt der Schutz bei 0 Required Approvals mit kompensierender expliziter menschlicher PR-Prüfung? Dieser Task ändert keine GitHub-Einstellung und gewährt keine Berechtigung.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Mensch beantwortet Q9 mit einem der Wege oder einer konkreten Alternative; Antwort und ggf. Voraussetzungen sind dokumentiert.
- [ ] #2 Q9 wird nach Antwort geschlossen; Änderungen an Branch Protection oder Collaborator-Rechten erfolgen nur im ausdrücklich freigegebenen Folgetask.
<!-- AC:END -->
