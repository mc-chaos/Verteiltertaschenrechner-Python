# Dokumentations-Index

Diese Dokumentation ist modular aufgebaut. Der Einstieg erfolgt über
[`README.md`](../README.md); diese Seite bildet den Index der Anker-Kette.

## Orientierung

- [`PROJECT.md`](PROJECT.md) — Projektübersicht, Ziele, Nicht-Ziele und Erfolgskriterien.
- [`principles.md`](principles.md) — Entwicklungsprinzipien und fachliche Verträge.
- [`workflow.md`](workflow.md) — Branches, Worktrees, Merge-Gate und Commits.
- [`quality.md`](quality.md) — Linter, Hooks und Testpyramide.
- [`security.md`](security.md) — Sicherheitsregeln, Container-Härtung und Secrets.
- [`auth.md`](auth.md) — Anmeldung, Rollen `admin`/`user`, per-User-Historie, Session- und Token-Konzept.
- [`task-management.md`](task-management.md) — Arbeit mit der `backlog`-CLI.
- [`architecture.md`](architecture.md) — Komponenten, gRPC- und Datenfluss.
- [`observability.md`](observability.md) — OpenTelemetry-Pipeline und `otel-tui`.
- [`session-log.md`](session-log.md) — Sitzungsprotokoll (S-001 ff.).
- [`abnahme.md`](abnahme.md) — Checkliste für die menschliche Abnahme (TASK-26).

## Architekturentscheidungen (ADRs)

- [`adr/index.md`](adr/index.md) — Übersicht der Architecture Decision Records.
- [`adr/ADR-001-stack-redis-streams.md`](adr/ADR-001-stack-redis-streams.md)
- [`adr/ADR-002-soap-frontend-backend.md`](adr/ADR-002-soap-frontend-backend.md) (abgelöst durch [ADR-013](adr/ADR-013-grpc-statt-soap.md))
- [`adr/ADR-003-single-port-otel-gateway.md`](adr/ADR-003-single-port-otel-gateway.md)
- [`adr/ADR-004-otel-mcp-debug-exporter.md`](adr/ADR-004-otel-mcp-debug-exporter.md)
- [`adr/ADR-005-pg-otel-and-full-otlp-signals.md`](adr/ADR-005-pg-otel-and-full-otlp-signals.md)
- [`adr/ADR-006-berechnungs-microservices.md`](adr/ADR-006-berechnungs-microservices.md)
- [`adr/ADR-007-oeffentliches-github-repository.md`](adr/ADR-007-oeffentliches-github-repository.md)
- [`adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md`](adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md)
- [`adr/ADR-009-lokale-session-auth-und-token-aussteller.md`](adr/ADR-009-lokale-session-auth-und-token-aussteller.md)
- [`adr/ADR-010-session-store-postgresql.md`](adr/ADR-010-session-store-postgresql.md)
- [`adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md`](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md)
- [`adr/ADR-012-collector-edge-net-and-otlp-tls.md`](adr/ADR-012-collector-edge-net-and-otlp-tls.md)
- [`adr/ADR-013-grpc-statt-soap.md`](adr/ADR-013-grpc-statt-soap.md)

## Product Decision Records (PDRs)

- [`pdr/index.md`](pdr/index.md) — Übersicht der Product Decision Records.
- [`pdr/PDR-001-auth-rollen-und-per-user-historie.md`](pdr/PDR-001-auth-rollen-und-per-user-historie.md)

## Projektgedächtnis

- [`Agent_Memory/wiki/index.md`](Agent_Memory/wiki/index.md) — persistentes Wiki.
- [`Agent_Memory/wiki/log.md`](Agent_Memory/wiki/log.md) — chronologisches Gedächtnis.

## Spezifikation und Plan

- [`superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md`](superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md) (historisch, 2026-12-06)
- [`superpowers/specs/2026-12-09-calcops-design.md`](superpowers/specs/2026-12-09-calcops-design.md)
- [`superpowers/specs/2026-12-15-auth-multiuser-design.md`](superpowers/specs/2026-12-15-auth-multiuser-design.md)
- [`superpowers/plans/2026-12-06-verteilter-taschenrechner-plan.md`](superpowers/plans/2026-12-06-verteilter-taschenrechner-plan.md) (historisch, 2026-12-06)

Für Authentifizierung, Rollen und per-User-Historie ist die Hauptspezifikation
von 2026-12-06 nicht mehr maßgeblich: Sie führt „Authentifizierung“ noch als
Nicht-Ziel. Maßgeblich sind stattdessen die neuere
[`2026-12-15-auth-multiuser-design.md`](superpowers/specs/2026-12-15-auth-multiuser-design.md)
sowie [ADR-009](adr/ADR-009-lokale-session-auth-und-token-aussteller.md),
[ADR-010](adr/ADR-010-session-store-postgresql.md) und
[ADR-011](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md)
(Zusammenfassung in [`auth.md`](auth.md)).

Die Spezifikation ist die führende Quelle für fachliche und technische Details.
Bei Widersprüchen gilt die Spezifikation, sofern keine neuere ADR-Entscheidung
bewusst davon abweicht.
