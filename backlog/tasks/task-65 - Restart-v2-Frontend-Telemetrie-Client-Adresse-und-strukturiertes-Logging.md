---
id: TASK-65
title: 'Restart v2: Frontend Telemetrie, Client-Adresse und strukturiertes Logging'
status: To Do
assignee: []
created_date: '2026-12-29T00:09:52Z'
labels: []
dependencies: []
ordinal: 226000
workflow_history:
  - at: '2026-12-29T00:09:52Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Folge-Task aus TASK-61-Validierung (Befund F5, 2026-12-29). Die Task-Beschreibung von TASK-61 nennt 'Client-Adresse ueber vertrauenswuerdigen Proxy-Header, strukturiertes Logging/OTel'; beides ist nicht implementiert und in docs/auth.md als offen dokumentiert. Analyse: 1) resolve_client_address (services/frontend/client_address.py, X-Forwarded-For nur bei vertrauenswuerdigem Proxy) im Frontend verdrahten (z. B. Login-Rate-Limit pro Client-Adresse/Benutzerkonto gem. Auth-Spezifikation Abschnitt Rate-Limits, sofern nicht bewusst global belassen) und 2) strukturiertes JSON-/OTel-Logging und OTel-Instrumentierung der Frontend-Berechnungsfluesse (calculator.frontend.requests, calculator.frontend.mq_wait.duration, Trace-/Span-ID-Korrelation) gemaess docs/observability.md und docs/architecture.md. Abhaengigkeit: TASK-61. Ergebnis der Analyse entscheidet ueber Sub-Tasks.
<!-- SECTION:DESCRIPTION:END -->
