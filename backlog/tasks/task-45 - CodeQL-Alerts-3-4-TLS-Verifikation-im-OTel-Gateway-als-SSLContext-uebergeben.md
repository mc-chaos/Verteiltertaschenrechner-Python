---
id: TASK-45
title: >-
  CodeQL-Alerts #3/#4: TLS-Verifikation im OTel-Gateway als SSLContext
  uebergeben
status: Done
assignee: []
created_date: '2026-12-28T11:41:52Z'
updated_date: '2026-12-28T11:58:56Z'
field_updated_at:
  status: '2026-12-28T11:58:56.136Z'
  content: '2026-12-28T11:58:56.136Z'
labels:
  - security
  - codeql
dependencies: []
ordinal: 206000
workflow_history:
  - at: '2026-12-28T11:41:53Z'
    status: To Do
  - at: '2026-12-28T11:42:04Z'
    from: To Do
    status: In Progress
  - at: '2026-12-28T11:58:56Z'
    from: In Progress
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
CodeQL meldet auf origin/main (945fdd62) zwei offene HIGH-Alerts (py/request-without-cert-validation, CWE-295) in services/frontend/otel_gateway.py:227-228. Ursache: build_otel_http_client uebergibt verify=<Pfad-String> und der Default ca_cert_file=None wird als moegliche Deaktivierung der Zertifikatspruefung gewertet; httpx deprecated verify=<str> und empfiehlt ssl.create_default_context(cafile=...). Die TLS-Pruefung soll explizit ueber einen pruefenden SSLContext erfolgen und nicht versehentlich deaktivierbar sein.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 build_otel_http_client uebergibt bei gesetzter CA-Datei einen ssl.SSLContext mit CERT_REQUIRED und check_hostname=True an httpx.AsyncClient statt eines Pfad-Strings
- [x] #2 Ohne CA-Datei bleibt verify=True erhalten
- [x] #3 Regressionstest prueft dass verify nie ein falsy Wert oder Pfad-String ist und die CA-Datei an ssl.create_default_context(cafile=...) uebergeben wird
- [x] #4 ruff und pyright und pytest tests/unit sind gruen
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. RED-Test in tests/unit/test_frontend_otel_tls.py: verify ist SSLContext mit CERT_REQUIRED/check_hostname; CA-Datei geht an ssl.create_default_context(cafile=...); kein falsy/Pfad-String. 2. Implementierung in services/frontend/otel_gateway.py mit ssl.create_default_context. 3. Gezielte Tests, ruff, pyright, gesamte Unit-Suite. 4. Merge nach main mit --no-ff und Worktree aufraeumen.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Umsetzung: build_otel_http_client uebergibt bei gesetzter CA-Datei ssl.create_default_context(cafile=...) als verify (SSLContext mit CERT_REQUIRED/check_hostname), ohne CA verify=True. RED-Test in tests/unit/test_frontend_otel_tls.py, Fix in services/frontend/otel_gateway.py. Gates: pytest tests/unit 708 passed, ruff, pyright 0, shellcheck, taplo, yamllint, bats 22/22, doctor gruen. Commits 94242dd (Test), 697175e (Fix), Merge 702455e. CodeQL-Alerts #3/#4 schliessen erst nach Push auf origin/main und neuem CodeQL-Lauf.
<!-- SECTION:NOTES:END -->
