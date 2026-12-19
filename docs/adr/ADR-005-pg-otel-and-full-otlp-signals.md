# ADR-005: PostgreSQL-OTel-Integration und vollständige OTLP-Signale

- Datum: 2026-12-06
- Status: Akzeptiert

> **Teilweise abgelöst:** [ADR-012](ADR-012-collector-edge-net-and-otlp-tls.md)
> präzisiert diese Entscheidung: Der Collector liegt zusätzlich im `edge_net`,
> und die OTLP-Haupteingänge `4317`/`4318` sind TLS-terminiert und OIDC-geschützt.
> Der [ADR-Index](index.md) führt den aktuellen Status.

## Kontext

Die bisherige Telemetrie verband Anwendungsanfragen über Traces und erfasste
bereits Infrastrukturmetriken. Für eine vollständige Beobachtbarkeit sollen
Browser, `frontend` und `backend` zusätzlich Metriken und trace-korrelierte
Logs exportieren. Ebenso sollen SQL-Operationen und PostgreSQL-Logs in derselben
OTLP-Pipeline sichtbar werden, ohne den Collector nach außen freizugeben.

Die Datenbank läuft als PostgreSQL 16.6. Die Anwendung verwendet `asyncpg` und
kann beim Datenbankzugriff den aktiven W3C-Trace-Kontext als
SQLCommenter-Kommentar voranstellen.

## Entscheidung

- Der Collector nimmt weiterhin OTLP über gRPC und HTTP entgegen und exportiert
  Traces, Metriken und Logs intern an `oteltui`.
- Die WebUI stellt für Browsertelemetrie neben
  `POST /otel/v1/traces` auch `POST /otel/v1/metrics` und
  `POST /otel/v1/logs` bereit. Nginx reicht nur diese definierten Signalpfade
  weiter; Ingest-Pfade erzeugen selbst keine Proxy-Spans.
- Browser-Spans einer einzelnen Interaktion werden in einem Trace-Payload
  gebündelt. Browser-HTTP-Spans erhalten Methode, Pfad und Antwortstatus als
  semantische Attribute.
- `frontend` und `backend` exportieren OTLP-Metriken und Python-Logs. Logs, die
  bei aktivem OTel-Kontext entstehen, übernehmen die zugehörige Trace- und
  Span-ID. Der Browser exportiert ebenfalls Metriken und Logs; Logs enthalten
  bei übergebenem Kontext die IDs der zugehörigen Interaktion.
- Das Datenbank-Image basiert auf `postgres:16.6-bookworm` und baut
  `cbandy/pg_otel` in einer separaten Build-Stufe aus einem festgelegten
  Upstream-Commit. PostgreSQL lädt die Extension über
  `shared_preload_libraries=pg_otel` und exportiert Traces und Logs als
  `calculator-postgresql`.
- PostgreSQL aktiviert `otel.sqlcommenter`. Repository-Abfragen ergänzen bei
  aktivem Trace einen SQLCommenter-Kommentar mit `traceparent`; `pg_otel`
  verwendet diesen Kontext zur Zuordnung der Datenbank-Spans.
- `GET /api/health` meldet neben den Span-Zählern auch angenommene
  Metrikpunkte und LogRecords. Die Bereitschaft von Datenbank und Redis bleibt
  vom separat ausgewiesenen Collector-Zustand unterscheidbar.

## Konsequenzen

- Browser-, Anwendungs- und Datenbankspans können entlang derselben Trace-ID
  ausgewertet werden; Anwendungslogs können über Trace- und Span-ID zugeordnet
  werden.
- Der Collector verarbeitet alle drei OTLP-Signale und der Readiness-Endpunkt
  stellt Empfangszähler für Traces, Metriken und Logs bereit.
- Die PostgreSQL-Extension wird beim Containerbau aus einem festgelegten Commit
  erstellt. Das Laufzeit-Image erhält das Extension-Artefakt und benötigt keine
  Build-Toolchain.
- Der Betrieb der Erweiterung ist an PostgreSQL 16 und die konfigurierten
  OTLP-Ziele gebunden. Der Collector bleibt ausschließlich im internen
  `core_net`.
- Redis-Pipeline, bedarfsgerechtes Pool-Reset und parallele Readiness-Prüfungen
  begrenzen zusätzliche Round-Trips unabhängig vom Signalexport.

