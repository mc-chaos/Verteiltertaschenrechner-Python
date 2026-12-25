---
id: TASK-35.8
title: 'S5: Client-Adresse ueber vertrauenswuerdigen Proxy-Header (F2:A)'
status: Done
assignee: []
created_date: '2026-12-19 09:22'
updated_date: '2026-12-19 09:33'
labels:
  - sicherheit
dependencies: []
parent_task_id: TASK-35
ordinal: 200000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Council-Mehrheit (Java, Rust): die echte Client-Adresse ueber den vertrauenswuerdigen Proxy-Header auswerten statt global pro Benutzername zu begrenzen. Unser Edge-Proxy setzt bisher kein X-Forwarded-For. Vorbedingung: der Proxy muss den Header selbst setzen/ueberschreiben, nie durchreichen; das Frontend vertraut ihm nur, wenn die Anfrage vom eigenen Proxy kommt.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 nginx setzt in den /api/- und OTLP-Locations proxy_set_header X-Forwarded-For $remote_addr; (ueberschreibt jeden Client-Wert).
- [ ] #2 Das Frontend nutzt X-Forwarded-For fuer den Login-Limiter-Schluessel nur, wenn der direkte Peer zur vertrauenswuerdigen Proxy-Adresse aufloest (konfigurierbarer Host, Default webui); sonst gilt die Peer-Adresse.
- [ ] #3 Ungueltige oder mehrdeutige Header-Werte (keine einzelne gueltige IP) werden ignoriert.
- [ ] #4 Tests belegen: Spoofing (untrusted Peer + Header) wird ignoriert, trusted Peer nutzt den Header, kaputte/mehrwertige Header fallen auf den Peer zurueck.
- [ ] #5 pytest, ruff und pyright sind gruen.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
F2:A umgesetzt: nginx ueberschreibt X-Forwarded-For mit remote_addr (API+OTLP); Frontend vertraut nur dem aufgeloesten Proxy-Host und nur einer gueltigen IP. 718 Unit-Tests, ruff, pyright gruen.
<!-- SECTION:NOTES:END -->
