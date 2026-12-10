---
id: TASK-21
title: 'Qualitaetsschranken: Werkzeugauflösung im Hook und yamllint-Kommentar'
status: In Progress
assignee: []
created_date: '2026-12-10 06:45'
updated_date: '2026-12-10 06:45'
labels:
  - tooling
  - hooks
  - yaml
dependencies: []
ordinal: 31000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Der pre-commit-Hook findet taplo nicht, weil das Werkzeug unter ~/.local/bin liegt und dieses Verzeichnis in nicht-interaktiven Shells nicht im PATH steht. Die TOML-Pruefung wurde deshalb stillschweigend uebersprungen. Zusaetzlich meldet yamllint einen Kommentar ohne Leerzeichen in der Collector-Konfiguration.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Der Hook findet taplo auch ohne PATH-Eintrag und die TOML-Pruefung laeuft tatsaechlich
- [ ] #2 Ein fehlendes Pflichtwerkzeug bricht den Commit mit einer klaren Meldung ab statt die Pruefung zu ueberspringen
- [ ] #3 doctor.sh meldet die Werkzeuge mit derselben Aufloesung
- [ ] #4 yamllint meldet keine Warnung mehr fuer die Collector-Konfiguration und der Debug-Toggle funktioniert unveraendert
<!-- AC:END -->
