---
id: TASK-39.16
title: 'V16: Session-Lesen und Nutzer-Laden zu einer Abfrage'
status: Done
assignee: []
created_date: '2026-12-18 19:42'
updated_date: '2026-12-19 02:01'
labels:
  - vereinfachung
  - laufzeit
dependencies: []
parent_task_id: TASK-39
ordinal: 182000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Ein DB-Roundtrip weniger pro Berechnung, Session und OTLP-Minting.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Nutzen ist mit Messgroesse belegt
- [ ] #2 Alle Tests bleiben gruen
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Session-Query liefert username+role mit; ein DB-Roundtrip pro Request gespart (2 -> 1). Bewusste Grenze: kein nachtraegliches Session-Loeschen mehr, wenn der Nutzer zwischen Lesen und Pruefen geloescht wird - Autoritaet ist der JOIN (NOT u.disabled).
<!-- SECTION:NOTES:END -->
