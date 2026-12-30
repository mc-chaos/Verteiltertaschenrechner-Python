---
id: TASK-76
title: 'RUND-2026-12-30-GH-CHECK: GitHub-Repository auditieren'
status: To Do
assignee:
  - orchestrator
created_date: '2026-12-30T11:41:35Z'
labels: []
dependencies: []
priority: high
type: task
ordinal: 249000
workflow_history:
  - at: '2026-12-30T11:41:36Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Read-only Bestandsaufnahme für Workroot-Rundruf RUND-2026-12-30-GH-CHECK am Repository mc-chaos/Verteiltertaschenrechner-Python, origin/main. Prüfe PRs, Issues/Änderungswünsche, Actions-CI und GitHub-Security-Einstellungen/Alerts; prüfe versionierte GitHub-Workflows gegen den vorhandenen CI/CD-Security-Scan. Für jeden Befund Ursachen, Beleg und konkrete Folgetasks/Remediation nach Projektregeln anlegen; keine Host-Berechtigungs-, Grant- oder opencode-Konfigurationsänderung ohne ausdrückliche Freigabe. Ergebnis mit aktuellem main-SHA/Prüfzeitpunkt an Workroot unter RUND-2026-12-30-GH-CHECK berichten.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Repository-Identität, Sichtbarkeit, Default-Branch und geprüfter origin/main-Commit/Zeitpunkt sind belegt.
- [ ] #2 Offene/neue PRs und Issues, zugehörige Reviews/Checks und Status sind aufgelistet; zu prüfende oder zu integrierende PRs werden nach Projekt-Gates weitergeroutet.
- [ ] #3 Fehlgeschlagene/flaky CI-Runs und aktuelle Warnungen sind mit Workflow/Run-ID/URL/Ergebnis geprüft.
- [ ] #4 Security-Settings, Branch-Protection, Dependabot-, Code-Scanning- und Secret-Scanning-Status sowie offene Security-Tickets/Alerts sind geprüft; nicht zugängliche Endpunkte sind als solche gekennzeichnet.
- [ ] #5 Workflows sind manuell nach CI/CD-Security-Regeln geprüft; Befunde haben IDs, Belege und passende Folgetasks.
- [ ] #6 Kurzbericht mit offenem Zustand und konkreten Ursachen an Workroot gesendet; keine unautorisierte Permission-/Sentinel-/opencode-Änderung.
<!-- AC:END -->
