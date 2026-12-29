---
id: TASK-61
title: >-
  Restart v2: Frontend Berechnungs-API, gRPC-Client, Redis-XREAD und
  OTel-Gateway
status: Done
assignee: []
created_date: '2026-12-28T20:10:13Z'
updated_date: '2026-12-29T00:13:50Z'
field_updated_at:
  content: '2026-12-29T00:13:50.173Z'
  status: '2026-12-29T00:13:50.173Z'
labels: []
dependencies:
  - TASK-60
references:
  - docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md
  - docs/auth.md
  - docs/architecture.md
priority: high
type: feature
ordinal: 222000
workflow_history:
  - at: '2026-12-28T20:10:13Z'
    status: To Do
  - at: '2026-12-29T00:13:50Z'
    from: To Do
    status: Done
    checked: {ac: [1, 2, 3, 4]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
Workroot TASK-2 (Restart v2), Frontend-Inkrement 2 (abhaengig von TASK-60). Basis: Spezifikationen unter docs/superpowers/specs/, docs/architecture.md, docs/auth.md. In einem Worktree/Branch per TDD: POST /api/calculate (Session+CSRF, Eigentuemer aus Session, gRPC SubmitCalculation an backend mit Bearer aud=backend, Ergebnisabholung ueber Redis XREAD), GET /api/history (Rollen-Leseregel user/admin, fremde/verborgene Eintraege 404), GET /api/results/{id}, Backend-Fehlerabbildung (422, 503 mit Retry-After, 401/403), OTel-Gateway (/otel/v1/traces, /otel/v1/metrics, /otel/v1/logs nur mit Session, Weiterleitung mit aud=otlp-collector-Token, andere /otel/-Pfade 404), Client-Adresse ueber vertrauenswuerdigen Proxy-Header, strukturiertes Logging/OTel. Out of scope: Auth-BFF (TASK-60), WebUI/Nginx (TASK-62), Compose/Collector/E2E (TASK-63).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Prover legt zuerst Unit-Tests fuer Calculate/History/Results/Fehlerabbildung/XREAD/OTel-Gateway an; RED-Nachweis vor Implementierung versioniert
- [x] #2 Smith implementiert Frontend-Berechnungs-API, gRPC-Client, Redis-Anbindung und OTel-Gateway bis GREEN, ohne Prover-Tests zu veraendern
- [x] #3 Doku/CHANGELOG nachgezogen; alle Pflichtgates gruen (ruff/format, pyright 0, pytest, shellcheck, taplo, yamllint, bats, check-docs --strict, skills-review-check --strict, doctor.sh)
- [x] #4 Worktree/Branch, unabhaengige Validierung, PR/CI/Merge, Sync 0/0, Backlog-Status
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Abschluss: Commits 95e967b..7927903; PR #50, Merge 86dfe65; 650 Unit-Tests; 13/13 Gates Exit 0; Validator GRUEN (F1-F4 behoben, F5 als TASK-65 nachverfolgt); RED-Nachweis docs/nachweise/task-61-red.txt; Doku CHANGELOG/README/docs/auth.md/docs/architecture.md/docs/observability.md/docs/security.md.
<!-- SECTION:NOTES:END -->

## Comments

<!-- COMMENTS:BEGIN -->
author: validator
created: 2026-12-28T23:58:01Z

---

Votum: ROT (unabhaengige Validierung 2026-12-29, Worktree feature/TASK-61-restart-frontend-calculation-api, Commit-Range 7b0f90d..da4e66b). Gates: 13/13 gruen, Exit 0; pytest 641 passed; ruff/format/pyright 0; shellcheck, taplo, yamllint, bats 22 ok, check-docs, skills-review, doctor.sh, uv lock, diff-check ok. Befunde: F1 mittel - Admin-Historie-SQL _LIST_UNION_SQL sortiert aussen nach id, id fehlt in der abgeleiteten Tabelle ranked (PostgreSQL-Fehler, Admin-Historie 502); F2 mittel - _redis_dsn baut redis://passwort@host/0 ohne fuehrenden Doppelpunkt, redis-py parst das Passwort als username (REDIS_PASSWORD-Auth kaputt); F3 leicht - unerwartete Parsefehler (malformed grpc-status-details-bin/RetryInfo, nicht-UTF8 Redis-Feld) entkommen der 502-Abbildung als 500; F4 leicht - neue Historien-SQL ohne SQLCommenter-traceparent trotz Observability-Doku; F5 Hinweis - Client-Adresse und strukturiertes Logging/OTel aus Task-Beschreibung nicht implementiert, in docs/auth.md transparent als offen ausgewiesen. RED-Nachweis 126 failed/498 passed plausibel; Rollen/Scopes und Trailer sauber. Details im Validator-Bericht.

---

author: validator
created: 2026-12-29T00:10:51Z

---

Votum: GRUEN (Nachvalidierung 2026-12-29, Worktree feature/TASK-61-restart-frontend-calculation-api, Branch-HEAD 7927903, Basis 7b0f90d; Commits 57b1796 prover und 7927903 smith). Gates: 13/13 gruen, Exit 0; pytest 650 passed; ruff, ruff format, pyright 0; shellcheck, taplo, yamllint, bats 22 ok, check-docs, skills-review, doctor.sh, uv lock, diff-check ok. F1-F4 als behoben bestaetigt: F1 Admin-Union-SQL mit id im ranked-Subquery ausfuehrbar (SQLite-Regressionstest); F2 Redis-Passwort-DSN jetzt einen fuehrenden Doppelpunkt vor dem Passwort (parse_url password gesetzt, username leer); F3 korrupte grpc-status-details-bin nutzen Fallback Retry-After 5, ungueltiges UTF-8 im Redis-Stream ergibt ResultStreamError (502); F4 alle drei Abfragen mit sql_with_traceparent (Trace-Praefix bei aktivem Trace, ohne Trace unveraendert). F5 (Client-Adresse, strukturiertes Logging/OTel) ist durch Orchestrator-Entscheidung als dokumentierter offener Punkt akzeptiert und wird per Folge-Task nachverfolgt; docs/auth.md Abschnitt Noch offen beschreibt den Stand korrekt; kein Merge-Blocker. Rollen/Scopes: 57b1796 nur tests/unit (prover), 7927903 nur services/frontend (smith), Trailer Role und Task vorhanden, keine verbotenen Pfade. Keine neuen Befunde.

---
<!-- COMMENTS:END -->
