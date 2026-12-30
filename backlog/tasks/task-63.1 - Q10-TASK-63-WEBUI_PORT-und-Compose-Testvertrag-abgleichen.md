---
id: TASK-63.1
title: '[Q10] TASK-63: WEBUI_PORT und Compose-Testvertrag abgleichen'
status: To Do
assignee:
  - Mensch
created_date: '2026-12-30T11:50:58Z'
labels: []
dependencies: []
parent_task_id: TASK-63
priority: high
type: task
ordinal: 251000
workflow_history:
  - at: '2026-12-30T11:50:58Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der freigegebene Spec-Delta `docs/superpowers/specs/2026-12-29-task-63-compose-collector-e2e-spec-delta.md` Abschnitt Compose, Netzwerke und Images verlangt den einzigen Host-Port auf Loopback mit `WEBUI_PORT`, Default `8110`, intern `8080`. Der bereits versionierte Test `tests/unit/test_compose_topology.py:101-105` verlangt stattdessen die wörtliche Teilzeichenkette `8110:8080`, die in der korrekten Compose-Interpolation `${WEBUI_PORT:-8110}:8080` wegen `}` nicht vorkommt. Der freigegebene Plan sagt zusätzlich, dass vorhandene Prüfdateien unverändert bleiben. Q10: Darf die Prover-owned Testassertion angepasst (und der entsprechende Planhinweis aktualisiert) werden, damit sie `WEBUI_PORT`-Interpolation samt Default 8110 und Loopback-Bindung prüft, während der Spec-Vertrag unverändert bleibt? Alternativ bitte den beabsichtigten Vertrag nennen. Keine Compose- oder Berechtigungsänderung wird durch diese Frage freigegeben. Warden meldet außerdem, dass Containerfiles unter `services/**` außerhalb seiner Schreibhoheit liegen; diese werden bei Fortsetzung an Smith geroutet und die Warden/Smith-Pfadgrenzen bleiben unverändert.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Mensch beantwortet Q10: Test/Plan an den freigegebenen WEBUI_PORT-Vertrag anpassen oder einen anderen konkreten Vertrag festlegen.
- [ ] #2 Antwort und resultierende Aufgaben-/Pfadgrenzen sind dokumentiert; keine Rollen- oder Berechtigungserweiterung ohne separate Vorabfreigabe.
<!-- AC:END -->
