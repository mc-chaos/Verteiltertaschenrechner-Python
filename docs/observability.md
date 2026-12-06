# Observability

## Ziel

Jede Anfrage soll als **ein zusammenhängender Trace** vom Browser über Nginx,
`frontend`, SOAP zum `backend`, inklusive `calculator.compute`, PostgreSQL und
Redis Streams, in `otel-tui` sichtbar sein. Zusätzlich werden Server-Metriken von
PostgreSQL und Redis erfasst.

## Signale und Endpunkte

- OTLP/gRPC: `otel-collector:4317`
- OTLP/HTTP: `otel-collector:4318`
- Collector-Healthcheck: `otel-collector:13133`
- interne Prometheus-Metriken: `otel-collector:8888/metrics`
- Export-Ziel für Traces, Metriken und Logs: `oteltui:4317`

Der Collector ist ausschließlich im `core_net` erreichbar. Nach außen wird nur
der gehärtete Pfad `POST /otel/v1/traces` über die WebUI angeboten.

## Pipeline

- **Receiver:** OTLP (gRPC und HTTP), PostgreSQL, Redis.
- **Prozessoren:** `memory_limiter`, `batch`.
- **Exporter:** OTLP nach `oteltui`.

Die PostgreSQL-Monitoring-Rolle `otel_monitor` hat ausschließlich `pg_monitor`.
Das Redis-Passwort wird über die Umgebung bereitgestellt und nicht im
Collector-Konfigurationsfile hinterlegt.

## Trace-Korrelation

- HTTP-`traceparent` wird über `httpx` automatisch propagiert.
- Der SOAP-Aufruf trägt denselben Trace-Kontext.
- Für den asynchronen Pfad wird über Redis Streams ein Span-Link aus dem
  gespeicherten `traceparent` erzeugt (`span_link_from_traceparent`).
- Browser-Span (`calculator-webui-browser`) und Nginx-Span
  (`calculator-webui-nginx`) teilen denselben Trace.

## Sichtbare Services in `otel-tui`

- `calculator-webui-browser`
- `calculator-webui-nginx`
- `calculator-frontend` (inkl. SOAP-Client-Span)
- `calculator-backend` (inkl. SOAP-Server-Span und `calculator.compute`)
- PostgreSQL- und Redis-Metriken

## Verifikation

`GET /api/health` meldet `collector_healthy`, `accepted_spans` und
`failed_spans`. Die E2E-Suite verlangt `accepted_spans > 0` und
`failed_spans == 0`, ohne dass ein Collector-Port zum Host offen ist.

## Bedienung von `otel-tui`

```bash
# Stack starten (erzeugt beim ersten Mal lokale Secrets)
scripts/stack-up.sh --init-local-secrets

# Terminal-UI mit den eingehenden Traces, Metriken und Logs oeffnen
podman attach calc-oteltui

# Mit Ctrl-P, Ctrl-Q wieder loesen, ohne den Container zu stoppen
```

`otel-tui` zeigt die Services `calculator-webui-browser`,
`calculator-webui-nginx`, `calculator-frontend` (inklusive SOAP-Client-Span),
`calculator-backend` (inklusive SOAP-Server-Span und `calculator.compute`) und
die PostgreSQL-/Redis-Metriken. Ein einzelner Trace verbindet Browser, Nginx,
Frontend, SOAP-Aufruf, Backend, Datenbank/Redis und den MQ-Consume-Span.

## E2E-Verifikation ohne offenen Collector-Port

`GET /api/health` wird ausschließlich über die WebUI auf Loopback abgefragt und
liefert `collector_healthy`, `accepted_spans` und `failed_spans`. Die
Playwright-Suite wartet nach den Berechnungen kurz auf den `batch`-Prozessor des
Collectors und verlangt `accepted_spans > 0` sowie `failed_spans == 0`.
