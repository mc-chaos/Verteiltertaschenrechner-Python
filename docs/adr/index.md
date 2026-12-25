# Architecture Decision Records (ADRs)

Architecture Decision Records dokumentieren wichtige, dauerhafte technische
Entscheidungen mit Kontext und Konsequenzen.

## Index

| ID | Titel | Status | Datum |
|---|---|---|---|
| [ADR-001](ADR-001-stack-redis-streams.md) | Redis Streams statt AMQP/NATS | Akzeptiert | 2026-12-06 |
| [ADR-002](ADR-002-soap-frontend-backend.md) | SOAP 1.1 zwischen Frontend und Backend | Abgelöst durch [ADR-013](ADR-013-grpc-statt-soap.md) | 2026-12-06 |
| [ADR-003](ADR-003-single-port-otel-gateway.md) | Single-Port-Expose mit internem OTel-Gateway | Akzeptiert (teilweise abgelöst durch [ADR-012](ADR-012-collector-edge-net-and-otlp-tls.md)) | 2026-12-06 |
| [ADR-004](ADR-004-otel-mcp-debug-exporter.md) | Schaltbarer Debug-Exporter für `otel-mcp` | Akzeptiert | 2026-12-06 |
| [ADR-005](ADR-005-pg-otel-and-full-otlp-signals.md) | PostgreSQL-OTel-Integration und vollständige OTLP-Signale | Akzeptiert (teilweise abgelöst durch [ADR-012](ADR-012-collector-edge-net-and-otlp-tls.md)) | 2026-12-06 |
| [ADR-006](ADR-006-berechnungs-microservices.md) | Berechnungs-Microservices für die Grundrechenarten | Akzeptiert | 2026-12-09 |
| [ADR-007](ADR-007-oeffentliches-github-repository.md) | Öffentliches GitHub-Repository für die Veröffentlichung | Akzeptiert | 2026-12-15 |
| [ADR-008](ADR-008-github-security-automation-und-pr-veroeffentlichung.md) | GitHub-Security-Automatisierung und PR-Veröffentlichung | Akzeptiert | 2026-12-15 |
| [ADR-009](ADR-009-lokale-session-auth-und-token-aussteller.md) | Lokale Session-Auth im BFF plus lokaler RS256-Token-Aussteller | Akzeptiert | 2026-12-15 |
| [ADR-010](ADR-010-session-store-postgresql.md) | Session-Store in PostgreSQL | Akzeptiert | 2026-12-15 |
| [ADR-011](ADR-011-eigene-users-tabelle-und-admin-verwaltung.md) | Eigene `users`-Tabelle und Admin-Verwaltung | Akzeptiert | 2026-12-16 |
| [ADR-012](ADR-012-collector-edge-net-and-otlp-tls.md) | Collector in `edge_net`, OTLP mit TLS und OIDC | Akzeptiert | 2026-12-18 |
| [ADR-013](ADR-013-grpc-statt-soap.md) | gRPC statt SOAP zwischen Frontend und Backend | Akzeptiert | 2026-12-21 |

## Format

Neue ADRs verwenden das Muster:

```text
# ADR-NNN: Titel

- Datum: JJJJ-MM-TT
- Status: Vorgeschlagen | Akzeptiert | Abgelöst | Verworfen

## Kontext
## Entscheidung
## Konsequenzen
```

ADRs sind unveränderlich. Eine spätere Entscheidung, die eine frühere ablöst,
wird als neuer ADR dokumentiert und verweist auf den abgelösten Eintrag.
