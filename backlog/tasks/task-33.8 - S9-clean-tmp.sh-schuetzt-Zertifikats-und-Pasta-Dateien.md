---
id: TASK-33.8
title: 'S9: clean-tmp.sh schuetzt Zertifikats- und Pasta-Dateien'
status: Done
assignee: []
created_date: '2026-12-18 19:18'
updated_date: '2026-12-19 00:31'
labels:
  - sicherheit
  - betrieb
dependencies: []
parent_task_id: TASK-33
ordinal: 92000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Niedrig: Das Standardziel tmp/ entfernt nach 60 Minuten auch Zertifikatsmaterial und containers-pasta.conf.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Zertifikatsverzeichnis und Pasta-Datei sind von den Standardzielen ausgenommen
- [ ] #2 Ein Test deckt die Ausnahme ab
<!-- AC:END -->
