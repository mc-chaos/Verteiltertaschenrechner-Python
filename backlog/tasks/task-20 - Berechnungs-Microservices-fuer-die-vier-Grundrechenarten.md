---
id: TASK-20
title: Berechnungs-Microservices fuer die vier Grundrechenarten
status: In Progress
assignee: []
created_date: '2026-12-09 20:18'
updated_date: '2026-12-09 20:18'
labels:
  - backend
  - microservices
  - otel
dependencies: []
ordinal: 20000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Das Backend berechnet nicht mehr selbst, sondern verteilt jeden Auftrag je nach Grundrechenart an einen von vier Microservices. Nach aussen bleibt der SOAP-Vertrag unveraendert; die Reihenfolge Rechnung, dann DB, dann MQ bleibt erhalten.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Jede der vier Grundrechenarten wird in einem eigenen Container berechnet
- [ ] #2 Das Backend fuehrt keine eigene Rechnung mehr aus und behaelt Validierung, Persistenz und MQ-Publish
- [ ] #3 Ein Ausfall oder Zeitlimit eines Microservices fuehrt nach Retry zu einem Fehler-Stream und es wird nichts persistiert
- [ ] #4 Der End-to-End-Trace laeuft durchgaengig durch Backend und Microservice
- [ ] #5 Alle Qualitaetsschranken sind gruen und der Stand ist per Merge mit --no-ff nach main integriert
<!-- AC:END -->
