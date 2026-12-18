---
id: TASK-25
title: 'GitHub-Repository: Best Practices, Dependabot und Security-Scanning'
status: Done
assignee: []
created_date: '2026-12-15 17:38'
updated_date: '2026-12-17 20:20'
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
- [x] #1 Bestandsaufnahme der GitHub-Einstellungen und des lokalen .github-Verzeichnisses liegt vor
- [x] #2 Abweichungen von den Best Practices sind benannt und priorisiert
- [x] #3 Schwesternprojekte wurden konsultiert (Bus-Nachricht und direkte Pruefung ihrer .github-Konfiguration)
- [x] #4 Dependabot-Konfiguration vorgeschlagen (uv, github-actions, docker)
- [x] #5 Security-Scanning vorgeschlagen (Code Scanning, Secret Scanning/Push-Protection, Dependency Review)
- [x] #6 Schreibhoheit fuer .github/ ist geklaert, bevor Workflows committet werden
- [x] #7 Dokumentation aktualisiert (ADR bzw. docs/quality.md)
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Bestandsaufnahme und Konfigurationen per gh api und Bus-Konsultation (Rust, Java) belegt; docker-Ecosystem bewusst nicht, da Containerfiles; Repo-Settings (Branch-Schutz, Private Vulnerability Reporting, sha_pinning) bleiben beim Menschen.
<!-- SECTION:NOTES:END -->
