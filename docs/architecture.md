# Architektur

## Komponenten

| Dienst | Rolle | Interner Port | Netz |
|---|---|---|---|
| `webui` | Nginx mit statischen Assets, einziger Host-Port | `8080`, `8081` (intern) | `edge_net` |
| `frontend` | FastAPI REST-API, SOAP-Client, OTel-Gateway | `8000`, `4317` | `edge_net`, `core_net` |
| `backend` | FastAPI SOAP-1.1-Server und Async-Worker | `8001` | `core_net` |
| `calc-add` | Addition per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `calc-sub` | Subtraktion per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `calc-mul` | Multiplikation per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `calc-div` | Division per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `db` | PostgreSQL 16.6 mit `pg_otel` und `calculations`-Tabelle | `5432` | `core_net` |
| `mq` | Redis 7 mit Streams | `6379` | `core_net` |
| `otel-collector` | OTLP-Receiver, Prozessoren, Exporter | `4317`, `4318`, `13133`, `8888` | `core_net`, `edge_net` |
| `oteltui` | Terminal-UI für Traces, Metriken und Logs | `4317` | `core_net` |

Der `otel-collector` ist zusätzlich zum `core_net` Mitglied im `edge_net`, um
den nur intern erreichbaren Nginx-`stub_status` unter
`webui:8081/stub_status` alle 30 s zu scrapen. Nginx bietet diesen Endpunkt auf
einem zweiten Listener an; der Port `8081` wird nicht am Host veröffentlicht.

## Datenfluss

1. Die WebUI sendet `POST /api/calculate` als JSON an das `frontend`.
2. Das `frontend` validiert, vergibt eine `calculation_id` (UUIDv4) und übergibt
   den Auftrag asynchron per SOAP 1.1 an das `backend`.
3. Das `backend` nimmt den Auftrag an und antwortet mit `202 Accepted`; der
   Worker führt ihn asynchron aus. Standardmäßig begrenzt ein Semaphore die
   gleichzeitige Ausführung auf 16 Tasks. `WORKER_MAX_CONCURRENCY` kann diesen
   Wert konfigurieren. Die Zahl angenommener, noch laufender Tasks ist durch
   `WORKER_MAX_PENDING` begrenzt und beträgt standardmäßig 128.
4. Der Worker leitet die Berechnung je nach Operator per HTTP/JSON an den
   passenden Dienst (`calc-add`, `calc-sub`, `calc-mul` oder `calc-div`) weiter.
   Der Dienst berechnet mit dem gemeinsamen `Decimal`-Kern und liefert einen
   formatierten Ergebnis-String zurück.
5. Bei erfolgreicher Antwort persistiert der Worker zuerst in PostgreSQL
   (`INSERT ... RETURNING created_at`) und stellt das Ergebnis **danach** in
   Redis Streams bereit (`XADD calc:result:<calculation_id>` mit `EXPIRE 60`).
   `XADD` und `EXPIRE` werden gemeinsam in einer Redis-Pipeline ausgeführt.
6. Das `frontend` wartet mit `XREAD COUNT 1 BLOCK 5000 STREAMS ... 0-0` auf das
   Ergebnis und gibt es an die WebUI zurück.
7. Für den unteren UI-Bereich liest das `frontend` die letzten zehn Einträge
   direkt aus PostgreSQL (`ORDER BY created_at DESC, id DESC LIMIT 10`).

Schlägt die Berechnung oder der Dispatch fehl, wird kein Datensatz angelegt und
kein Erfolgsereignis veröffentlicht; der Worker schreibt ein
`status="error"`-Event in den Stream. Ein Fehler beim Datenbank-Write nach dem
`202` führt ebenfalls zum Fehler-Event. Das `frontend` antwortet jeweils mit
`502 Bad Gateway`. Die Reihenfolge für erfolgreiche Ergebnisse bleibt
Berechnung, Datenbank-Insert und danach MQ-Publish.

Ist die Warteschlange des Workers voll, nimmt das `backend` den SOAP-Auftrag
nicht an und antwortet mit HTTP `503` sowie einem SOAP-`soapenv:Server`-Fault.

## SOAP 1.1 (intern)

- Endpunkt: `POST http://backend:8001/ws/calculator`
- WSDL: `GET http://backend:8001/ws/calculator.wsdl`
- Namespace: `urn:verteilter-taschenrechner:soap:v1`
- Service: `CalculatorSoapService`, Operation `SubmitCalculation`
- Content-Type: `text/xml; charset=utf-8`
- Parsing ausschließlich mit `defusedxml`.

Ungültige Eingaben liefern einen standardkonformen `<soapenv:Fault>`; das
`frontend` bildet diesen auf `HTTP 422` ab.

## Datenmodell

```sql
CREATE TABLE IF NOT EXISTS calculations (
    id BIGSERIAL PRIMARY KEY,
    calculation_id UUID NOT NULL UNIQUE,
    operand_a NUMERIC(24, 10) NOT NULL,
    operator VARCHAR(1) NOT NULL CHECK (operator IN ('+', '-', '*', '/')),
    operand_b NUMERIC(24, 10) NOT NULL,
    result NUMERIC(36, 10) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_no_div_zero CHECK (NOT (operator = '/' AND operand_b = 0))
);
```

Ein absteigender Index auf `(created_at DESC, id DESC)` beschleunigt den
Verlaufsabruf.

## Laufzeit und Readiness

Der `asyncpg`-Pool verwendet `reset_stateless_pg_connection`: Eine Verbindung
wird nur bei tatsächlich offener Transaktion mit `ROLLBACK` zurückgesetzt.
Für die zustandslosen Projektabfragen entsteht beim normalen Zurücklegen kein
zusätzlicher SQL-Round-Trip.

`GET /api/health` führt Readiness-Prüfungen für Datenbank, Redis und Collector
parallel aus. Die JSON-Antwort enthält `db`, `mq`, `collector_healthy` sowie
`accepted_spans`, `failed_spans`, `accepted_metric_points` und
`accepted_log_records`. `status` und HTTP-Statuscode richten sich nach Datenbank
und Redis; der Collector-Zustand bleibt separat sichtbar.

## Observability-Datenfluss

Der Browser überträgt die Spans einer UI-Interaktion gemeinsam über einen
einzigen POST an `POST /otel/v1/traces`; Metriken und trace-korrelierte Logs
laufen über `POST /otel/v1/metrics` und `POST /otel/v1/logs`. Nginx reicht alle
drei Signalpfade an das interne Frontend-Gateway weiter, das die OTLP-Payloads
zum Collector leitet. FastAPI schließt die ASGI-Span-Arten `receive` und `send`
aus und der Ingest selbst wird nicht instrumentiert.

Frontend-, Backend- und calcops-Python-Logs übernehmen Trace- und Span-ID des
aktiven Kontexts. Das Backend erzeugt für die Weiterleitung den Span
`calculator.dispatch`; der Zielservice erzeugt `calculator.compute`. Die
HTTP-Anfrage-Spans des Browsers enthalten Methode, Pfad und Antwortstatus.
Backend-Metriken umfassen `calculator.backend.calculations` und
`calculator.backend.compute.duration`; Frontend-Metriken umfassen
`calculator.frontend.requests` und `calculator.frontend.mq_wait.duration`.
Der Browser erfasst `webui.interaction.duration_ms`. Die calcops-Services
exportieren `calculator.calcops.computations` und
`calculator.calcops.compute.duration`. Die Backend-Metriknamen bleiben
unverändert.

Die Datenbank basiert auf `postgres:16.6-bookworm`. Das mehrstufige Image baut
`cbandy/pg_otel` aus einem festgelegten Commit. PostgreSQL lädt die Extension
über `shared_preload_libraries=pg_otel`, exportiert Traces und Logs unter dem
Dienstnamen `calculator-postgresql` und wertet SQLCommenter-`traceparent`-
Kommentare aus. Repository-Abfragen ergänzen diesen Kommentar, wenn ein
aktiver Trace-Kontext vorliegt. Weitere Signal- und Pipeline-Details stehen in
[Observability](observability.md) und
[ADR-005](adr/ADR-005-pg-otel-and-full-otlp-signals.md).

## Gemeinsamer Kern

`services/shared/` enthält Modelle, Decimal-Arithmetik, die
Operandenvalidierung `parse_operand`, SOAP-Protokoll und OTel-Helfer. `frontend`,
`backend` und die calcops-Services teilen diese Logik, damit Validierung,
Formatierung und Serialisierung identisch sind.

## Entscheidungen

- [`ADR-001`](adr/ADR-001-stack-redis-streams.md) — Redis Streams statt AMQP/NATS.
- [`ADR-002`](adr/ADR-002-soap-frontend-backend.md) — SOAP 1.1 zwischen
  `frontend` und `backend`.
- [`ADR-003`](adr/ADR-003-single-port-otel-gateway.md) — Single-Port-Expose mit
  internem OTel-Gateway.
- [`ADR-004`](adr/ADR-004-otel-mcp-debug-exporter.md) — schaltbarer Debug-Exporter
  für `otel-mcp`.
- [`ADR-005`](adr/ADR-005-pg-otel-and-full-otlp-signals.md) — PostgreSQL-OTel-
  Integration und OTLP-Traces, -Metriken und -Logs.
- [`ADR-006`](adr/ADR-006-berechnungs-microservices.md) —
  Berechnungs-Microservices für die Grundrechenarten.
