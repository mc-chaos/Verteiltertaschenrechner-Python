---
id: TASK-44
title: WebUI-Zugriff per HTTPS/TLS
status: Done
assignee: []
created_date: '2026-12-21 20:29'
updated_date: '2026-12-21 20:49'
labels:
  - direktive-2026-12-21
milestone: m-1
dependencies: []
type: feature
ordinal: 205000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Umsetzung der Direktive 2026-12-21 (Bus-Dokument `docs/24978c5ea6c632b1-direktive-2026-12-21-mensch.md`): WebUI-Zugriff ausschließlich per HTTPS/TLS.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 WebUI nur über HTTPS erreichbar
- [ ] #2 Zertifikate lokal erzeugt und gitignoriert
- [ ] #3 HTTP-Verhalten definiert (Redirect oder zu)
- [ ] #4 Doku und Tests
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
WebUI nur ueber HTTPS (nginx listen 8080 ssl); selbstsigniertes Zertifikat unter tmp/webui-tls (gitignored), read-only gemountet; Health-Check mit -k; E2E auf https. 725 Unit-Tests, Bats 16/16, pyright 0.
<!-- SECTION:NOTES:END -->
