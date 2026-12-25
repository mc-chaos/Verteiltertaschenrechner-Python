# ADR-003: Single-Port-Expose mit internem OTel-Gateway

- **Datum:** 2026-12-06
- **Status:** Akzeptiert

> **Teilweise abgelöst:** [ADR-012](ADR-012-collector-edge-net-and-otlp-tls.md)
> präzisiert diese Entscheidung: Der Collector liegt zusätzlich im `edge_net`,
> die OTLP-Haupteingänge `4317`/`4318` sind TLS-terminiert und OIDC-geschützt,
> und das Nginx-Relay zielt auf den Receiver `otlp/nginx` (`4320`). Der
> [ADR-Index](index.md) führt den aktuellen Status.

## Kontext

Die Anwendung soll möglichst wenig Angriffsfläche bieten. Zugleich müssen
API-Aufrufe und Browser-Telemetrie von außen in das interne Netz gelangen, ohne
`frontend`, `backend`, `db`, `mq` oder `otel-collector` direkt zu exponieren.

## Entscheidung

Nur `webui` exponiert einen Host-Port, und zwar auf Loopback
(`http://localhost:8080`). Das `edge_net` enthält ausschließlich `webui` und
`frontend`. Alle internen Dienste liegen im `core_net`.

Das `frontend` fungiert als kontrolliertes Gateway:

- `/api/**` wird von Nginx an `frontend:8000` weitergereicht.
- `POST /otel/v1/traces` wird gehärtet an `frontend:8000` und von dort an
  `otel-collector:4318` weitergeleitet (maximal 256 KiB, nur `POST`,
  Rate-Limit).
- Nginx-OTel-gRPC wird über einen lokalen Relay-Port `:4317` im `frontend` an
  `otel-collector:4317` weitergegeben.

## Konsequenzen

- **Positiv:** ein einziger exponierter Port, klare Vertrauensgrenze,
  `otel-collector` bleibt vollständig intern.
- **Positiv:** Browser-Telemetrie ist möglich, ohne den Collector preiszugeben.
- **Negativ:** Das `frontend` trägt zusätzliche Gateway-Verantwortung
  (Rate-Limit, Größenlimit, Relay). Diese Verantwortung ist bewusst und getestet.
- **Sicherheit:** Der OTLP-Pfad weist falsche Methoden (`405`) und über große
  Payloads (`413`) bereits am Gateway ab.
