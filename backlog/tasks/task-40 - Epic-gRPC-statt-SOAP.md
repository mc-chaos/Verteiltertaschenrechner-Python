---
id: TASK-40
title: '[Epic] gRPC statt SOAP'
status: To Do
assignee: []
created_date: '2026-12-21 20:28'
updated_date: '2026-12-21 21:45'
labels:
  - direktive-2026-12-21
milestone: m-1
dependencies: []
type: feature
ordinal: 201000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Umsetzung der Direktive 2026-12-21 (Bus-Dokument `docs/24978c5ea6c632b1-direktive-2026-12-21-mensch.md`): SOAP durch gRPC ersetzen. Bestehende SOAP-Schnittstelle wird vollständig durch gRPC abgelöst.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Proto-Vertrag für die Berechnung versioniert
- [ ] #2 Backend stellt den gRPC-Service bereit, Frontend nutzt ihn als Client, SOAP/WSDL entfernt
- [ ] #3 Compose/Ports/Healthcheck angepasst
- [ ] #4 Tests angepasst, SOAP-spezifische Tests entfernt
- [ ] #5 SOAP-ADRs per Supersede abgelöst, Doku aktualisiert
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
gRPC statt SOAP umgesetzt: proto3-Vertrag CalculatorService.SubmitCalculation, eingecheckte Stubs, Backend-Servicer (Port 50051) mit Metadata-Auth und RetryInfo, Frontend-Client mit HTTP-Mapping, ADR-013 loest ADR-002 ab, SOAP-Module und defusedxml entfernt, Tests migriert (703 Unit gruen).
<!-- SECTION:NOTES:END -->
