# Observability

## Ziel

Anwendungsanfragen sollen als **ein zusammenhängender Trace** vom Browser über
Nginx, `frontend`, SOAP zum `backend`, inklusive `calculator.compute`,
PostgreSQL und Redis Streams, in `otel-tui` sichtbar sein. Der OTLP-Upload des
Browsers wird dabei nicht als zusätzlicher Nginx-Proxy-Span instrumentiert.
Zusätzlich werden Server-Metriken von PostgreSQL und Redis erfasst.

## Signale und Endpunkte

- OTLP/gRPC: `otel-collector:4317`
- OTLP/HTTP: `otel-collector:4318`
- Collector-Healthcheck: `otel-collector:13133`
- interne Prometheus-Metriken: `otel-collector:8888/metrics`
- Export-Ziel für Traces, Metriken und Logs: `oteltui:4317`

Der Collector ist ausschließlich im `core_net` erreichbar. Nach außen wird nur
der gehärtete Pfad `POST /otel/v1/traces` über die WebUI angeboten. Für diesen
Ingest-Pfad sind Nginx-Tracing und Trace-Kontext-Verarbeitung abgeschaltet; der
Proxy leitet weder `traceparent` noch `tracestate` weiter. Andere Pfade unter
`/otel/` liefern unmittelbar `404`, ohne auf die WebUI-Dateiauslieferung
zurückzufallen oder Nginx-Spans zu erzeugen.

Auch das Frontend erzeugt beim Ingest keine eigenen Spans: FastAPI schließt
`/otel/**` von eingehenden Server-Spans aus, und die HTTP-Weiterleitung des
OTLP-Payloads an den Collector läuft mit unterdrückter `httpx`-Instrumentierung.
Zusammen mit `otel_trace off;` in Nginx erzeugt das Hochladen eines Browser-Spans
somit keine zusätzlichen Ingest- oder Weiterleitungs-Spans.

## Pipeline

- **Receiver:** OTLP (gRPC und HTTP), PostgreSQL, Redis.
- **Prozessoren:** `memory_limiter`, `filter/drop_healthz`, `batch`.
- **Exporter:** OTLP nach `oteltui`.

Der Trace-Filter verwirft Spans für `/healthz`, sowohl anhand der URL-Attribute
(`url.path`, `http.target`, `http.route`) als auch anhand des Span-Namens. Damit
werden auch ASGI-Unterspans wie `GET /healthz http send` herausgefiltert. Der
Filter ist ausschließlich in der `traces`-Pipeline eingebunden; Metriken und
Logs durchlaufen ihn nicht.

Die PostgreSQL-Monitoring-Rolle `otel_monitor` hat ausschließlich `pg_monitor`.
Das Redis-Passwort wird über die Umgebung bereitgestellt und nicht im
Collector-Konfigurationsfile hinterlegt.

## Collector-Konfiguration neu laden

Das Compose-Setup bindet das Verzeichnis `services/otel` schreibgeschützt in den
Collector ein. Da das Verzeichnis und nicht die einzelne Konfigurationsdatei
gemountet wird, bleibt auch ein atomarer Austausch der Host-Datei im laufenden
Container sichtbar.

Nach einer Änderung kann die Konfiguration mit
`scripts/reload-otel-collector.sh` live übernommen werden. Das Skript validiert
die Konfiguration zuerst mit
`podman exec <collector> /otelcol-contrib validate --config=/etc/otelcol-contrib/otel-collector-config.yaml`
im laufenden Collector-Container. Nur bei erfolgreicher Validierung sendet es
anschließend `SIGHUP` an den Collector; der Container wird dabei nicht neu
gestartet.

## Trace-Korrelation

- HTTP-`traceparent` wird über `httpx` automatisch propagiert.
- Der SOAP-Aufruf trägt denselben Trace-Kontext.
- Für den asynchronen Pfad wird über Redis Streams ein Span-Link aus dem
  gespeicherten `traceparent` erzeugt (`span_link_from_traceparent`).
- Bei Anwendungsanfragen teilen Browser-Span (`calculator-webui-browser`) und
  Nginx-Span (`calculator-webui-nginx`) denselben Trace. Der separate OTLP-Upload
  erzeugt keinen Nginx-Proxy-Span.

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
