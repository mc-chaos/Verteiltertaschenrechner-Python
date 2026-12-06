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
Ingest-Pfad sind Nginx-Tracing und Trace-Kontext-Verarbeitung abgeschaltet.
Andere Pfade unter `/otel/` liefern unmittelbar `404`, ohne auf die
WebUI-Dateiauslieferung zurückzufallen oder Nginx-Spans zu erzeugen.

Auch das Frontend erzeugt beim Ingest keine eigenen Spans: FastAPI schließt
`/otel/**` von eingehenden Server-Spans aus, und die HTTP-Weiterleitung des
OTLP-Payloads an den Collector läuft mit unterdrückter `httpx`-Instrumentierung.
Zusammen mit `otel_trace off;` in Nginx erzeugt das Hochladen eines Browser-Spans
somit keine zusätzlichen Ingest- oder Weiterleitungs-Spans.

## Pipeline

- **Receiver:** OTLP (gRPC und HTTP), PostgreSQL, Redis.
- **Prozessoren:** `memory_limiter`, `filter/drop_healthz`, `batch`.
- **Standard-Exporter:** OTLP nach `oteltui`.
- **Optionaler Debug-Exporter:** `otlphttp/otel_mcp` für Traces; standardmäßig
  deaktiviert. Details zur Umschaltung stehen unter
  [Debugging mit `otel-mcp`](#debugging-mit-otel-mcp).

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

## Debugging mit `otel-mcp`

Der Collector enthält den optionalen OTLP/HTTP-JSON-Exporter `otlphttp/otel_mcp`
mit dem Endpoint `http://host.containers.internal:4319`. Er sendet JSON ohne
Kompression und wiederholt fehlgeschlagene Exporte nicht. Der Exporter ist
standardmäßig deaktiviert; `oteltui` bleibt der normale Exportpfad.

Mit dem Toggle lässt sich die markierte Zeile in der Traces-Pipeline aktivieren,
deaktivieren oder der Zustand abfragen:

```bash
scripts/toggle-otel-debug.sh on
scripts/toggle-otel-debug.sh status
scripts/toggle-otel-debug.sh off
```

Bei laufendem `otel-collector` validiert das Skript die Konfiguration und löst
eine Live-Neuladung per `SIGHUP` aus. Ein Neustart des Containers ist nicht
erforderlich. Die Entscheidung und Details zum Toggle sind in
[`ADR-004`](adr/ADR-004-otel-mcp-debug-exporter.md) festgehalten.

## Trace-Korrelation

- HTTP-`traceparent` wird über `httpx` automatisch propagiert.
- Der SOAP-Aufruf trägt denselben Trace-Kontext.
- Für den asynchronen Pfad wird über Redis Streams ein Span-Link aus dem
  gespeicherten `traceparent` erzeugt (`span_link_from_traceparent`).
- Bei Anwendungsanfragen teilen Browser-Span (`calculator-webui-browser`) und
  Nginx-Span (`calculator-webui-nginx`) denselben Trace. Der separate OTLP-Upload
  erzeugt keinen Nginx-Proxy-Span.
- Für den initialen Seitenaufruf injiziert Nginx die Trace- und Span-ID in das
  `otel-traceparent`-Meta-Element der HTML-Seite. Der beim `DOMContentLoaded`
  ausgelöste Browser-Span für `GET /api/history` übernimmt diese `traceId` und
  wird damit dem initialen Seitenaufruf zugeordnet. Statische Assets und
  `/healthz` werden ohne Nginx-Tracing ausgeliefert.
- Die Cache-Regeln verhindern, dass ein Browser beim Neuladen einen veralteten
  Wert des `otel-traceparent`-Meta-Elements wiederverwendet. `/` und
  `/index.html` erhalten `Cache-Control: no-store, no-cache, must-revalidate`;
  im HTML-Auslieferungs-`location /` deaktivieren `etag off;` und
  `if_modified_since off;` ETag- und Last-Modified-Validierung. Statische
  Assets erhalten `Cache-Control: no-cache`. Für `/api/*` und `/otel/*` wird
  kein `Cache-Control`-Header gesetzt. Die serverweiten Sicherheitsheader
  bleiben auch in den Locations wirksam.
- Eine Berechnungsinteraktion wird von `ui.calculate` umfasst. Der
  `POST /api/calculate` und der anschließende `GET /api/history` verwenden
  dieselbe `traceId` und werden als Kind-Spans über `parentSpanId` unter diesem
  Interaktions-Span erfasst. Diese Interaktion bildet ihren eigenen Trace.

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
