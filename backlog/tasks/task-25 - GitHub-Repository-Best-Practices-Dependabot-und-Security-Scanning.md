---
id: TASK-25
title: 'GitHub-Repository: Best Practices, Dependabot und Security-Scanning'
status: In Progress
assignee: []
created_date: '2026-12-15 17:38'
updated_date: '2026-12-15 17:38'
labels: []
dependencies: []
ordinal: 35000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Das oeffentliche Repository https://github.com/mc-chaos/Verteiltertaschenrechner-Python soll den gaengigen GitHub-Best-Practices entsprechen. Zu pruefen sind Repo-Einstellungen (Branch-Schutz, Secret Scanning, Code Scanning, Dependabot-Alerts, Community-Profil) und fehlende Dateien. Anschliessend werden passende Konfigurationen fuer Dependabot und Security-Scanning erstellt. Schwesternprojekte (Rust, Java, nodejs) werden ueber den Agent-Bus und direkt befragt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Bestandsaufnahme der GitHub-Einstellungen und des lokalen .github-Verzeichnisses liegt vor
- [ ] #2 Abweichungen von den Best Practices sind benannt und priorisiert
- [ ] #3 Schwesternprojekte wurden konsultiert (Bus-Nachricht und direkte Pruefung ihrer .github-Konfiguration)
- [ ] #4 Dependabot-Konfiguration vorgeschlagen (uv, github-actions, docker)
- [ ] #5 Security-Scanning vorgeschlagen (Code Scanning, Secret Scanning/Push-Protection, Dependency Review)
- [ ] #6 Schreibhoheit fuer .github/ ist geklaert, bevor Workflows committet werden
- [ ] #7 Dokumentation aktualisiert (ADR bzw. docs/quality.md)
<!-- AC:END -->
