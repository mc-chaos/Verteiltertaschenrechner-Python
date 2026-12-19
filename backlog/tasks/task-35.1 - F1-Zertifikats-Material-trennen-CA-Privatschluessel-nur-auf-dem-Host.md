---
id: TASK-35.1
title: 'F1: Zertifikats-Material trennen - CA-Privatschluessel nur auf dem Host'
status: In Progress
assignee: []
created_date: '2026-12-18 19:17'
updated_date: '2026-12-19 00:25'
labels:
  - sicherheit
  - threat-model
dependencies: []
parent_task_id: TASK-35
ordinal: 78000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Mittel: Das Zertifikatsverzeichnis wird samt CA- und Server-Privatschluessel in alle Sender-Container gemountet. Ein kompromittierter interner Dienst koennte Zertifikate ausstellen oder den Collector impersonieren.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Sender-Container sehen nur das oeffentliche CA-Zertifikat
- [ ] #2 Der Collector sieht nur Server-Zertifikat und Server-Schluessel
- [ ] #3 Der CA-Privatschluessel bleibt host-only und nicht gemountet
- [ ] #4 TLS-Export und Collector-Ingest bleiben funktionsfaehig
- [ ] #5 Validierung ist im Task dokumentiert
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Live nachgewiesen (Stack up/down Exit 0): Sender /certs nur ca.crt, Collector nur server.crt/key (UID 10001), CA-Key host-only 700/600. Collector zaehlte accepted spans/metrics/logs > 0, refused == 0, keine TLS-Fehler. stack-up.sh-Fix committet.
<!-- SECTION:NOTES:END -->
