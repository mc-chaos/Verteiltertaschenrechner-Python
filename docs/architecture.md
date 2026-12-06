# Architektur

## Komponenten

| Dienst | Rolle | Interner Port | Netz |
|---|---|---|---|
| `webui` | Nginx mit statischen Assets, einziger Host-Port | `8080` | `edge_net` |
| `frontend` | FastAPI REST-API, SOAP-Client, OTel-Gateway | `8000`, `4317` | `edge_net`, `core_net` |
| `backend` | FastAPI SOAP-1.1-Server und Async-Worker | `8001` | `core_net` |
| `db` | PostgreSQL 16 mit `calculations`-Tabelle | `5432` | `core_net` |
| `mq` | Redis 7 mit Streams | `6379` | `core_net` |
| `otel-collector` | OTLP-Receiver, Prozessoren, Exporter | `4317`, `4318`, `13133`, `8888` | `core_net` |
| `oteltui` | Terminal-UI für Traces und Metriken | `4317` | `core_net` |

## Datenfluss

1. Die WebUI sendet `POST /api/calculate` als JSON an das `frontend`.
2. Das `frontend` validiert, vergibt eine `calculation_id` (UUIDv4) und übergibt
   den Auftrag asynchron per SOAP 1.1 an das `backend`.
3. Das `backend` nimmt den Auftrag an und antwortet mit `202 Accepted`; der
   Worker führt ihn asynchron aus. Standardmäßig begrenzt ein Semaphore die
   gleichzeitige Ausführung auf 16 Tasks. `WORKER_MAX_CONCURRENCY` kann diesen
   Wert konfigurieren. Die Zahl angenommener, noch laufender Tasks ist durch
   `WORKER_MAX_PENDING` begrenzt und beträgt standardmäßig 128.
4. Der Worker berechnet mit `Decimal`, persistiert zuerst in PostgreSQL
   (`INSERT ... RETURNING created_at`) und stellt das Ergebnis **danach** in
   Redis Streams bereit (`XADD calc:result:<calculation_id>` mit `EXPIRE 60`).
5. Das `frontend` wartet mit `XREAD COUNT 1 BLOCK 5000 STREAMS ... 0-0` auf das
   Ergebnis und gibt es an die WebUI zurück.
6. Für den unteren UI-Bereich liest das `frontend` die letzten zehn Einträge
   direkt aus PostgreSQL (`ORDER BY created_at DESC, id DESC LIMIT 10`).

Schlägt der Datenbank-Write nach dem `202` fehl, schreibt der Worker ein
`status="error"`-Event in den Stream; das `frontend` antwortet dann mit
`502 Bad Gateway`.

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

## Gemeinsamer Kern

`services/shared/` enthält Modelle, Decimal-Arithmetik, SOAP-Protokoll und
OTel-Helfer. `frontend` und `backend` teilen diese Logik, damit Validierung,
Formatierung und Serialisierung identisch sind.

## Entscheidungen

- [`ADR-001`](adr/ADR-001-stack-redis-streams.md) — Redis Streams statt AMQP/NATS.
- [`ADR-002`](adr/ADR-002-soap-frontend-backend.md) — SOAP 1.1 zwischen
  `frontend` und `backend`.
- [`ADR-003`](adr/ADR-003-single-port-otel-gateway.md) — Single-Port-Expose mit
  internem OTel-Gateway.
