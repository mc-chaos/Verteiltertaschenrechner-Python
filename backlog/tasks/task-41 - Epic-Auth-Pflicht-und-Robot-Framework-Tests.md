---
id: TASK-41
title: '[Epic] Auth-Pflicht und Robot-Framework-Tests'
status: Done
assignee: []
created_date: '2026-12-21 20:29'
updated_date: '2026-12-21 21:11'
labels:
  - direktive-2026-12-21
milestone: m-1
dependencies: []
type: feature
ordinal: 202000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Umsetzung der Direktive 2026-12-21 (Bus-Dokument `docs/24978c5ea6c632b1-direktive-2026-12-21-mensch.md`): Anonymen Zugriff unterbinden und Robot-Framework-Tests für Auth-Flows bereitstellen.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Ohne Anmeldung kein Zugriff auf Rechner/API
- [ ] #2 Robot-Test: Login funktioniert
- [ ] #3 Robot-Test: anonym gesperrt
- [ ] #4 Robot-Test: Logout funktioniert
- [ ] #5 Robot-Test: Userwechsel nach Logout
- [ ] #6 Robot-Test: History pro User getrennt
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Robot-Suite (Login, anonyme Sperre, Logout, Userwechsel, getrennte History) live 5/5 gruen; Runner scripts/run-robot.sh; TLS-Zertifikatsrechte fuer Container-UID 101 korrigiert.
<!-- SECTION:NOTES:END -->
