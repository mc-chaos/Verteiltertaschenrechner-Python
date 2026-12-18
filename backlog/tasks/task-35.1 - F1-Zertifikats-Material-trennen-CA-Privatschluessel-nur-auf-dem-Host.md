---
id: TASK-35.1
title: 'F1: Zertifikats-Material trennen - CA-Privatschluessel nur auf dem Host'
status: In Progress
assignee: []
created_date: '2026-12-18 19:17'
updated_date: '2026-12-18 19:55'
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
Mount-Trennung umgesetzt und committet (05e7631, SELinux-Fix 641860c): Sender nur ca.crt, Collector nur server.crt/key, CA-Key host-only. Live-TLS-Nachweis blockiert: config/local-secrets.conf fehlen OTLP_CLIENT_ID/OTLP_CLIENT_SECRET. Aktuelles Layout: tmp/otlp-tls/ca, tmp/otlp-tls/server, tmp/otlp-tls-private.
<!-- SECTION:NOTES:END -->
