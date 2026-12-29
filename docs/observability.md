# Observability

> **Restart v2:** TASK-61 stellt die sessiongeschützten OTLP-POST-Routen im
> Frontend bereit; TASK-62 ergänzt WebUI-Assets und Nginx-Konfiguration mit
> Trace-/OTLP-Einstellungen. Compose-/Container-/Collector-Einbindung und
> E2E-Prüfung folgen in TASK-63. Die nachfolgenden vollständigen
> Collector-Pipelines und Stack-Nachweise beschreiben die frühere
> Stack-Integration, nicht den derzeit integrierten Restart-v2-Stack.

## Ziel

Anwendungsanfragen sollen als **zusammenhängende Trace-Kette** vom Browser über
Nginx und `frontend` bis zum `backend`, dessen `calculator.dispatch`-Span und
den `calculator.compute`-Span des zuständigen Rechenservice bis zu PostgreSQL
und Redis Streams in `otel-tui` sichtbar sein. Der gRPC-Aufruf zwischen
`frontend` und `backend` wird dabei nicht per OTel instrumentiert; die
Korrelation der beiden Trace-Bäume läuft über den `traceparent` im
Redis-Stream. Der OTLP-Upload des
Browsers wird dabei nicht als zusätzlicher Nginx-Proxy-Span instrumentiert.
Traces, Metriken und Logs werden über OTLP gesammelt. PostgreSQL liefert mit
`pg_otel` zusätzlich native SQL-Traces und Logs; PostgreSQL- und Redis-
Servermetriken werden ebenfalls erfasst.

## Restart-v2-Stand

`services/webui/nginx.conf` aktiviert Nginx-Tracing, propagiert Trace-Kontext
und setzt den Exporter-Endpunkt `frontend:4317`. Der HTML-Pfad injiziert
`traceparent` in die Meta-Angabe; statische Assets sowie die drei OTLP-
Ingest-Pfade sind vom Nginx-Tracing und der Trace-Kontext-Verarbeitung
ausgenommen. Die Nginx-/Frontend-/Collector-Verbindung ist im Compose-Stack
noch nicht eingebunden (TASK-63).

`app.js` nutzt `tracedFetch`, um den aus der HTML-Meta-Angabe gelesenen
`traceparent` an Browser-API-Aufrufe anzuhängen. Nach einer Berechnung ruft die
UI die Exportfunktionen für einen Browser-Span, einen Metrik-Datenpunkt und ein
LogRecord mit `traceId`/`spanId` auf. Die Exporte sind best effort und
blockieren die UI nicht. Die Verbindung der Nginx-/Frontend-OTLP-Pfade zum
Collector bleibt TASK-63.

`GET /api/health` liefert im aktuellen Frontend-Code nur `status` und `db`.
Collector-Readiness und angenommene/abgewiesene OTLP-Zähler, die in der
früheren Stack-Beschreibung weiter unten aufgeführt sind, sind für Restart v2
noch nicht verfügbar (TASK-63).

## Signale und Endpunkte

- OTLP/gRPC: `otel-collector:4317` (TLS, OIDC)
- OTLP/HTTP: `otel-collector:4318` (TLS, OIDC)
- OTLP/HTTP für `pg_otel`: `otel-collector:4319` (Receiver `otlp/pg`, ohne
  Authentifizierung, nicht am Host veröffentlicht; erreichbar aus `core_net`
  und – wegen des Scraping-Zugangs – auch aus `edge_net`)
- OTLP/gRPC für Nginx: `otel-collector:4320` (Receiver `otlp/nginx`, ohne TLS
  und Authentifizierung, nur Traces, nicht am Host veröffentlicht)
- Nginx-OTel-Exporter: `frontend:4317` (transparentes TCP-Relay im Frontend,
  ohne TLS und Token, Ziel `otel-collector:4320`)
- Collector-Healthcheck: `otel-collector:13133`
- interne Prometheus-Metriken: `otel-collector:8888/metrics` (nur
  Collector-Selbstmetriken; Anwendungs- und Infrastrukturmetriken exportiert der
  Collector nach `oteltui`)
- Export-Ziel für Traces, Metriken und Logs: `oteltui:4317`

Die Eingänge `4317` und `4318` terminieren TLS mit `server.crt`/`server.key`
unter `/certs`. Compose bindet dafür getrennte Verzeichnisse schreibgeschützt
als `/certs` ein: Die OTLP-Sender (`frontend`, `backend`, `calc-add`,
`calc-sub`, `calc-mul`, `calc-div`) sehen nur `./tmp/otlp-tls/ca` (enthält
`ca.crt`), der `otel-collector` nur `./tmp/otlp-tls/server` (enthält
`server.crt` und `server.key`). `scripts/stack-up.sh` erzeugt fehlende CA- und
Server-Zertifikate (30 Tage Gültigkeit) und erneuert sie, sobald weniger als
48 h Restlaufzeit bleiben; der CA-Privatschlüssel bleibt host-only unter
`tmp/otlp-tls-private/` (chmod 700, nicht gemountet).
Die gRPC-Sender vertrauen der CA über `OTLP_CA_CERT_FILE`; der Wert wird vom
Stack (`podman-compose.yml`) gesetzt und ist in `config/env-template` deshalb
nur kommentiert erwähnt. gRPC-CallCredentials erfordern einen sicheren
Channel. Der `otlp/pg`-Eingang auf
`4319` ist bewusst ungeschützt und ohne TLS, weil `pg_otel` keine Tokens
erneuern kann; er ist unauthentifiziert und nicht am Host veröffentlicht.
Erreichbar ist er aus `core_net` und – weil der Collector auch im `edge_net`
hängt – technisch auch aus `edge_net`. Das Restrisiko ist in
[Sicherheit](security.md) und
[ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md) dokumentiert.

Analog ist `otlp/nginx` auf `4320` ein bewusst ungeschützter gRPC-Eingang ohne
TLS und Authentifizierung, der ausschließlich Traces in die Traces-Pipeline
einspeist. Der OTel-Exporter der Nginx-Seite sendet an `frontend:4317`; das
dortige transparente TCP-Relay leitet die Verbindung ohne TLS und Token an
`otel-collector:4320` weiter (Listen-Port `4317`, Ziel-Default `4320`). Die
Eingänge `4317` und `4318` bleiben davon unberührt und verlangen weiterhin TLS
und OIDC.

Der Collector hängt im `core_net` und zusätzlich im `edge_net`, damit er den nur
intern erreichbaren Nginx-`stub_status` unter `webui:8081/stub_status` scrapen
kann; ein Collector-Port wird nicht am Host veröffentlicht. Über die WebUI
werden die gehärteten Pfade `POST /otel/v1/traces`, `POST /otel/v1/metrics` und
`POST /otel/v1/logs` angeboten. Für diese Ingest-Pfade sind Nginx-Tracing und
Trace-Kontext-Verarbeitung abgeschaltet. Andere Pfade unter `/otel/` liefern
unmittelbar `404`, ohne auf die WebUI-Dateiauslieferung zurückzufallen oder
Nginx-Spans zu erzeugen.

Auch das Frontend erzeugt beim Ingest keine eigenen Spans: FastAPI schließt
`/otel/**` von eingehenden Server-Spans aus, und die HTTP-Weiterleitung des
OTLP-Payloads an den Collector läuft mit unterdrückter `httpx`-Instrumentierung.
Zusammen mit `otel_trace off;` in Nginx erzeugt das Hochladen von Browser-
Telemetrie somit keine zusätzlichen Ingest- oder Weiterleitungs-Spans.

## Pipeline

- **Receiver:** OTLP (gRPC und HTTP), OTLP für `pg_otel` (`otlp/pg`, Port
  `4319`, ohne Authentifizierung), OTLP für Nginx (`otlp/nginx`, Port `4320`,
  ohne Authentifizierung, nur Traces), PostgreSQL, Redis, Nginx.
- **Prozessoren:** `memory_limiter`, `attributes/redact`, `transform/redact`,
  `filter/drop_healthz` (nur Traces), `batch`.
- **Standard-Exporter:** OTLP nach `oteltui` für Traces, Metriken und Logs.
- **Optionaler Debug-Exporter:** `otlphttp/otel_mcp` für Traces; standardmäßig
  deaktiviert. Details zur Umschaltung stehen unter
  [Debugging mit `otel-mcp`](#debugging-mit-otel-mcp).

Der Trace-Filter `filter/drop_healthz` ist ausschließlich in der
`traces`-Pipeline eingebunden; Metriken und Logs durchlaufen ihn nicht. Trotz
seines Namens verwirft er neben Health- auch SQL-Probe-Spans. Konfiguriert ist
`error_mode: ignore`; die Regeln in
`services/otel/otel-collector-config.yaml` sind:

- **`/healthz`:** Spans, deren `url.path`, `http.target` oder `http.route`
  gleich `/healthz` ist, sowie Span-Namen, die auf ` /healthz` oder
  ` /healthz http send` enden. Damit werden auch ASGI-Unterspans wie
  `GET /healthz http send` herausgefiltert.
- **PostgreSQL-Probe-Spans:** Spans mit
  `service.name=calculator-postgresql`, `db.operation.name=SELECT` und der
  Null-`parent_span_id` (Wurzel-Spans ohne eingehendes `traceparent`) sowie
  Spans desselben Service mit `db.user=otel_monitor`. Das erfasst die
  Health-Probes und die Receiver-Scrapes der Monitoring-Rolle; echte
  `INSERT`/`SELECT`-Spans aus dem Rechenpfad erben einen Parent aus der
  Anwendung und bleiben erhalten.
- **`SELECT 1`:** Spans mit `db.statement` oder `db.query.text` gleich
  `SELECT 1`.

Die PostgreSQL-Monitoring-Rolle `otel_monitor` hat ausschließlich `pg_monitor`.
Das Redis-Passwort wird über die Umgebung bereitgestellt und nicht im
Collector-Konfigurationsfile hinterlegt.

### Zentrale Redaction und Datenklassifikation

Der Collector entfernt sensible Attribute zentral, bevor Telemetrie exportiert
wird. Beide Prozessoren sind in allen drei Pipelines (`traces`, `metrics`,
`logs`) eingebunden (`services/otel/otel-collector-config.yaml`):

- **`attributes/redact`** löscht exakt benannte, bekannte sensible Schlüssel:
  `authorization`, `cookie`, `set-cookie`,
  `http.request.header.authorization` und
  `http.response.header.set-cookie`.
- **`transform/redact`** ist der namensbasierte Catch-all: Er löscht per
  `delete_matching_keys` alle Attribute, deren Name auf
  `(?i)(token|secret|password)` passt – für Span-Attribute (Traces),
  Log-Attribute (Logs) und Metrik-Datenpunkte (Metriken).

Welche Datenklassen die Telemetrie enthalten kann und wie sie behandelt werden:

| Datenklasse | Beispiele in der Telemetrie | Behandlung im Collector |
|---|---|---|
| Credentials und Secrets | `Authorization`-Header, Bearer-Workload-Tokens, Passwörter, Client-Secrets | entfernt (`attributes/redact` für die Header; `transform/redact` für Attributnamen mit `token`/`secret`/`password`) |
| Session- und Cookie-Daten | Session-Cookie, CSRF-Cookie, `Set-Cookie`-Antwortheader | entfernt (`cookie`, `set-cookie`, `http.response.header.set-cookie`) |
| Personenbezogene Daten | Benutzername, Rolle, `user_id`/`owner_sub`/`owner_name` | bleibt erhalten; die Redaction entfernt diese Attribute nicht |
| Berechnungs- und Betriebsdaten | SQL-Text (`db.statement`, `db.query.text`), Span-Namen, HTTP-Pfade und -Statuscodes, Metrikwerte, Infrastruktur-Attribute | bleibt erhalten |

`db.statement` wird bewusst nicht angetastet: `filter/drop_healthz` wertet es
aus, um SQL-Probe-Spans zu verwerfen. Die Redaction ist namensbasiert (Catch-all)
bzw. auf bekannte Schlüssel begrenzt; sensible Werte unter unauffälligen
Attributnamen, in freiem Log-Text oder in Resource-Attributen entfernt sie
nicht. Die verbleibenden Restrisiken (fehlende Retention, unauthentifizierte
Senken) stehen in [Sicherheit](security.md#bedrohungen-stride).

### Startreihenfolge und Healthcheck

- **Kein In-Container-Healthcheck:** Das Collector-Image
  `docker.io/otel/opentelemetry-collector-contrib:0.114.0` ist
  upstream-distroless und enthält weder eine Shell noch `curl`/`wget`. Ein
  Healthcheck-Kommando im Container ist daher nicht möglich. Die
  `health_check`-Extension lauscht zwar auf `13133`, ist aber nur im internen
  Netz erreichbar; der Collector veröffentlicht keinen Port am Host.
- **Startreihenfolge:** In `podman-compose.yml` startet `otel-collector` nach
  `frontend` (`depends_on: service_healthy`), weil der OIDC-Authenticator die
  Discovery am Issuer `http://frontend:8000` benötigt. Die Sender `frontend`,
  `backend` und `calcops` hängen bewusst nicht vom Collector ab: Andernfalls
  entstünde ein Zyklus (der Collector wartet auf `frontend`, die Sender würden
  auf den Collector warten), den `podman-compose` mit einem `RecursionError`
  abbricht. OTLP-Exporte puffern und wiederholen fehlgeschlagene Sendungen; ein
  später startender Collector ist deshalb unkritisch.
- **Bereitschaftsprüfung:** `scripts/stack-up.sh` wartet nach dem Start auf
  `/api/health` des Frontends (über die WebUI, standardmäßig 90 s) und nicht
  auf den Collector.

## OTLP-Authentifizierung

- **Sender:** `frontend`, `backend` und `calcops` authentifizieren sich am
  Collector mit kurzlebigen Workload-Tokens (`aud=otlp-collector`). Gemintet
  werden sie im Frontend über `POST /auth/workload-token`
  (Client-Credentials). Die Sender lesen die Konfiguration über
  `credentials_from_env` (`OTLP_TOKEN_URL`, `OTLP_CLIENT_ID`,
  `OTLP_CLIENT_SECRET`, CA über `OTLP_CA_CERT_FILE`). Ohne diese
  Konfiguration baut der Sender einen ungesicherten Kanal ohne Token auf; da
  die Eingänge `4317`/`4318` TLS und OIDC verlangen, schlägt der Export dann
  fehl.
- **Collector:** Der Collector prüft die OTLP-Eingänge (gRPC 4317,
  HTTP 4318) über TLS per OIDC-Authenticator. Issuer ist das Frontend
  (`http://frontend:8000`), die Audience lautet `otlp-collector`; die JWKS
  werden über den Discovery-Endpunkt `GET /.well-known/openid-configuration`
  gefunden.
- **PostgreSQL-`pg_otel`:** `pg_otel` sendet OTLP/HTTP an den eigenen,
  bewusst unauthentifizierten Receiver `otlp/pg` auf Port `4319`. Dieser
  Eingang ist nie am Host veröffentlicht; erreichbar ist er aus `core_net` und
  – wegen der `edge_net`-Mitgliedschaft des Collectors – technisch auch aus
  `edge_net` ([Sicherheit](security.md),
  [ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md)).
  Belegt ist die GUC `otel.otlp_headers` (nur Superuser) — statische Header
  sind damit möglich, aber es gibt kein Token-Refresh/OIDC-Client-Flow. Die
  DB-Telemetrie bleibt daher eine offene Ausnahme; die Collector-Prüfung der
  Eingänge `4317`/`4318` wird dafür nicht global abgeschaltet.
- **Nginx-`otlp/nginx`:** Der OTel-Exporter der Nginx-Seite kann weder TLS noch
  kurzlebige OIDC-Tokens erneuern und sendet deshalb gRPC an das transparente
  TCP-Relay des Frontends auf `4317`; dieses leitet ohne TLS und Token an den
  unauthentifizierten Receiver `otlp/nginx` auf `4320` weiter. Der Receiver ist
  nur in der Traces-Pipeline eingebunden und nie am Host veröffentlicht
  ([Sicherheit](security.md),
  [ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md)).
- **Status:** Die Stack-Verifikation (Auth end-to-end) ist erfolgt: ohne
  Bearer antwortet der Collector mit `401`, mit gültigem Token mit `200`;
  TLS ist end-to-end belegt (Nachweis:
  [`nachweise/t26-abnahme-technisch.txt`](nachweise/t26-abnahme-technisch.txt)).
  Automatisierte Unit-, Integrations-, Playwright-E2E- und Negativtests der
  Auth-Pfade sind vorhanden (siehe [Auth](auth.md#umsetzungsstand)).

### OTLP-Client-Secret rotieren

Die OTLP-Sender (`frontend`, `backend`, `calcops`) melden sich am Frontend mit
den Client-Credentials `OTLP_CLIENT_ID` und `OTLP_CLIENT_SECRET` an; geprüft
werden sie an `POST /auth/workload-token`. Damit eine Rotation ohne Ausfall
verläuft, akzeptiert das Frontend während des Übergangs zusätzlich den
vorherigen Secret-Wert:

1. Den neuen Wert als `OTLP_CLIENT_SECRET` und den bisherigen als
   `OTLP_CLIENT_SECRET_PREVIOUS` setzen.
2. Den `frontend`-Container neu starten. Das Frontend akzeptiert jetzt den
   aktuellen und den vorherigen Wert.
3. Die übrigen Sender (`backend`, `calcops`) neu starten, damit auch sie das
   neue Secret verwenden.
4. `OTLP_CLIENT_SECRET_PREVIOUS` leeren und das Frontend erneut neu starten,
   damit der alte Wert nicht mehr akzeptiert wird.

Der aktuelle `OTLP_CLIENT_SECRET` gilt immer; `OTLP_CLIENT_SECRET_PREVIOUS` ist
optional und nur für die Dauer einer Rotation gedacht. Leere Werte werden
ignoriert (`services/frontend/config.py`, `services/frontend/app.py`). Nur der
`frontend`-Container erhält `OTLP_CLIENT_SECRET_PREVIOUS` (`podman-compose.yml`);
in `config/env-template` steht dafür ein leerer Platzhalter, echte Werte gehören
ausschließlich in `config/local-secrets.conf`. Ein nicht akzeptiertes Secret
beantwortet `POST /auth/workload-token` mit `401 invalid_client`.

## Signale und Instrumentierung

- **Traces:** Browser-, Nginx-, Frontend-, Backend- und calcops-Spans sowie
  SQL-Spans aus PostgreSQL. Nginx-Spans erreichen den Collector über den
  OTel-Exporter der Nginx-Seite (gRPC an `frontend:4317`, Relay nach
  `otel-collector:4320`). Das Backend erzeugt `calculator.dispatch`; der
  Rechenservice erzeugt `calculator.compute`. Dessen OpenTelemetry-Service-Name
  ist je nach Operation `calculator-add`, `calculator-sub`, `calculator-mul`
  oder `calculator-div`. Die Browser-Anfrage-Spans verwenden die HTTP-Attribute
  `http.request.method`, `url.path` und `http.response.status_code`.
- **Browser-Bündelung:** Die Spans einer einzelnen UI-Interaktion werden in
  einem OTLP-Trace-POST übertragen. Metrik und Log-Export erfolgen jeweils über
  ihre eigenen OTLP-Signalpfade.
- **Metriken:** Die Anwendungen exportieren unter anderem
  `calculator.backend.calculations`,
  `calculator.backend.compute.duration`,
  `calculator.frontend.requests` und
  `calculator.frontend.mq_wait.duration`; diese Backend-Metriknamen bleiben
  unverändert. Die Rechenservices exportieren
  `calculator.calcops.computations` und
  `calculator.calcops.compute.duration`. Der Browser exportiert
  `webui.interaction.duration_ms`. PostgreSQL und Redis liefern zusätzlich
  Infrastrukturmetriken. Nginx-Performance-Metriken (`nginx_*`) erfasst der
  Collector über den `nginx`-Receiver vom internen `stub_status`-Endpunkt
  `webui:8081/stub_status` (Intervall 30 s); Port `8081` ist nicht am Host
  veröffentlicht. Die Dauer-Metriken sind SDK-Histogramme; Perzentile wertet
  das Observability-Backend (Collector bzw. `oteltui`) aus den exportierten
  Histogrammen aus, nicht die Anwendung selbst.
- **Logs:** Python-Logs aus `frontend`, `backend` und `calcops` werden bei
  aktivem Trace-Kontext mit Trace- und Span-ID als OTLP-Logs ausgegeben.
  Browser-Logs enthalten bei übergebenem Trace-Kontext die IDs der zugehörigen
  Interaktion; PostgreSQL-Logs werden durch `pg_otel` exportiert.
- **SQL-Korrelation:** Repository-Abfragen ergänzen bei aktivem Trace einen
  SQLCommenter-Kommentar im Format
  `/*traceparent='…'*/`. `pg_otel` wertet diesen Kontext aus und verbindet
  PostgreSQL-Spans mit der aufrufenden Anwendung.

Die PostgreSQL-Image-Stufe baut `cbandy/pg_otel` für PostgreSQL `16.6-bookworm`
aus einem festgelegten Upstream-Commit. Im Laufzeitdienst sind
`shared_preload_libraries=pg_otel`, der Dienstname `calculator-postgresql`
sowie Trace-, Log- und SQLCommenter-Export aktiviert.

### Signalumfang je Komponente

Die Anforderung „jede Komponente sendet Traces, Metriken und Logs per OTLP“ ist
nicht für jeden Container wörtlich erfüllt. Belegt durch Code und Konfiguration
gilt tatsächlich:

| Komponente | Traces | Metriken | Logs | Beleg und Begründung |
|---|---|---|---|---|
| `webui` (Nginx) | ja | nein | nein | Das Nginx-OTel-Modul ist nur für Traces konfiguriert (`otel_trace on` in `services/webui/nginx.conf`, Ziel `otlp/nginx`). Nginx-Performance-Metriken holt der Collector per Scrape vom internen `stub_status`. |
| Browser-JavaScript | ja | ja | ja | `services/webui/static/otel-browser.js` sendet an `/otel/v1/traces`, `/otel/v1/metrics` und `/otel/v1/logs`; Nginx reicht diese Pfade an das Frontend-Gateway weiter. |
| `backend` | ja | ja | kein OTLP-Log-Provider im Backend-Telemetrie-Setup | `create_backend_app` instrumentiert FastAPI und aktiviert `HTTPXClientInstrumentor`; `services/backend/telemetry.py` baut Tracer und Meter Provider mit optionalen OTLP/gRPC-Exportern. Der Worker erzeugt `calculator.dispatch` sowie `calculator.backend.calculations` und `calculator.backend.compute.duration`. |
| `calc-add`, `calc-sub`, `calc-mul`, `calc-div` | ja | ja | kein OTLP-Log-Provider in `services/calcops/app.py` | `services/calcops/app.py` baut je Anwendung Tracer und Meter Provider mit optionalen OTLP/gRPC-Exportern und instrumentiert FastAPI. |
| `db` (PostgreSQL mit `pg_otel`) | ja | nein (kein OTLP) | ja | `pg_otel` exportiert Traces und Logs (`otel.export_traces=on`, `otel.export_logs=on` in `podman-compose.yml`); einen Metrik-Export gibt es dort nicht. PostgreSQL-Metriken erfasst der Collector über den `postgresql`-Receiver per Scrape. |
| `mq` (Redis) | nein | nein (kein OTLP) | nein | Redis exportiert selbst keine Signale. Der Collector holt Redis-Metriken über den `redis`-Receiver per Scrape. |
| `oteltui` | – | – | – | Reine Senke: empfängt OTLP auf `4317` und sendet selbst nichts. |
| `otel-collector` | – | – | – | Kein Anwendungssender: nimmt OTLP und Scrape-Daten an und exportiert Traces, Metriken und Logs an `oteltui`; seine Selbstmetriken veröffentlicht er auf `8888` (Prometheus-Reader). |

Damit gilt: Alle drei Anwendungssignale erreichen den Collector über OTLP – aus
den instrumentierten Diensten (`4317`), aus dem Browser (über das
Frontend-Gateway) und aus der Datenbank (nur Traces und Logs über `otlp/pg`).
Die Infrastruktur-Metriken von PostgreSQL, Redis und Nginx werden nicht per OTLP
gepusht, sondern vom Collector per Scrape abgeholt. Die Metriken-Pipeline des
Collectors umfasst deshalb neben `otlp` auch die Receiver `postgresql`, `redis`
und `nginx`; die Traces-Pipeline bindet `otlp`, `otlp/pg` und `otlp/nginx`, die
Logs-Pipeline `otlp` und `otlp/pg` ein (`services/otel/otel-collector-config.yaml`).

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
mit dem Endpoint `http://host.containers.internal:4319` (Host-Port des
Debug-Werkzeugs `otel-mcp`). Er sendet JSON ohne Kompression und wiederholt
fehlgeschlagene Exporte nicht. Der Exporter ist standardmäßig deaktiviert;
`oteltui` bleibt der normale Exportpfad.

Die Portnummer `4319` hat dabei zwei getrennte Bedeutungen: Der **Host-Port
`4319`** gehört dem Debug-Werkzeug `otel-mcp`, das auf dem Host-Loopback lauscht
und nicht Teil des Compose-Stacks ist
([ADR-004](adr/ADR-004-otel-mcp-debug-exporter.md)). Der **Container-Port
`4319`** ist der OTLP/HTTP-Receiver `otlp/pg` des `otel-collector` für
`pg_otel`. Ein Konflikt ist ausgeschlossen, solange der Collector-Port nie am
Host veröffentlicht wird: Der Collector hat keinen Host-Port
([ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md)), und der Container
erreicht `otel-mcp` über `host.containers.internal`. Würde `4319` künftig am
Host veröffentlicht, müsste der Konflikt mit dem Debug-Port neu bewertet
werden.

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

## Trace-Korrelation im früheren vollständigen Stack

Die folgenden Laufzeitbeispiele stammen aus der früheren vollständigen
Stack-Integration und beschreiben nicht vollständig den aktuellen Restart-v2-
Stand. Die aktuelle Trace-Propagation und Browser-Exporte stehen unter
[Restart-v2-Stand](#restart-v2-stand); die durchgängige Collector-Verbindung
ist TASK-63.

- HTTP-`traceparent` wird über `httpx` automatisch propagiert.
- gRPC wird nicht per OTel instrumentiert; es gibt keinen gRPC-Client- oder
  -Server-Span. Die Korrelation zwischen Frontend- und Backend-Trace läuft über
  den `traceparent` im Redis-Stream.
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
- Die Browser-Spans dieser Interaktion werden gemeinsam in einem OTLP-POST
  übertragen; HTTP-Anfrage-Spans enthalten Methode, Pfad und Antwortstatus.
- Backend- und Frontend-Logs übernehmen den aktiven OTel-Kontext. Sofern ein
  Span aktiv ist, lassen sich die LogRecords über Trace- und Span-ID zuordnen.
- PostgreSQL-Abfragen erhalten über SQLCommenter einen aktiven W3C-Trace-Kontext.
  `pg_otel` nutzt ihn für die Zuordnung der Datenbank-Spans.

## Laufzeitoptimierungen im früheren Stack

- `asyncpg` setzt eine Pool-Verbindung nur dann mit `ROLLBACK` zurück, wenn
  tatsächlich eine Transaktion offen ist. Projektabfragen sind zustandslos;
  beim normalen Zurücklegen entfällt dadurch der zusätzliche Reset-Round-Trip.
- Redis veröffentlicht den Stream-Eintrag (`XADD`) und setzt dessen Ablaufzeit
  (`EXPIRE`) in einer transaktionalen Pipeline (`MULTI`/`EXEC`) und damit
  atomar in einem Round-Trip.
- Die frühere Stack-Integration startete Datenbank-, Redis- und
  Collector-Prüfungen für `GET /api/health` parallel. Im aktuellen
  Restart-v2-Code prüft dieser Endpunkt nur die Datenbank (siehe
  [Restart-v2-Stand](#restart-v2-stand)).
- FastAPI-Instrumentierung lässt die ASGI-Span-Arten `receive` und `send` aus.

## Sichtbare Services im früheren vollständigen Stack

- `calculator-webui-browser`
- `calculator-webui-nginx`
- `calculator-frontend` (REST- und MQ-Spans)
- `calculator-backend` (gRPC-Servicer und `calculator.dispatch`)
- `calculator-add` (mit `calculator.compute`)
- `calculator-sub` (mit `calculator.compute`)
- `calculator-mul` (mit `calculator.compute`)
- `calculator-div` (mit `calculator.compute`)
- `calculator-postgresql` (SQL-Spans und Logs über `pg_otel`)
- PostgreSQL-, Redis- und Nginx-Metriken sowie korrelierte Anwendungs- und
  Browser-Logs

## Verifikation im früheren vollständigen Stack

Die folgenden Felder und E2E-Aussagen beschreiben die frühere
Stack-Integration, nicht den aktuellen Restart-v2-Code. `GET /api/health`
meldete dort `collector_healthy`, `accepted_spans`,
`accepted_spans_by_receiver`, `failed_spans`, `refused_spans`,
`accepted_metric_points` und `accepted_log_records`. Die E2E-Suite verlangt,
dass Traces, Metrikpunkte und LogRecords angenommen wurden und
`failed_spans == 0`, ohne dass ein Collector-Port zum Host offen ist. Der
Readiness-Status `status` richtet sich nach Datenbank und Redis; der
Collector-Zustand und seine Signalzähler werden separat ausgewiesen.

`collector_healthy` meldet, ob der Health-Endpunkt des Collectors (`13133`) mit
`200` antwortet. Die Zähler liest das Frontend aus den Prometheus-Metriken unter
`8888/metrics` und summiert je Metrikname alle Label-Kombinationen, also alle
Receiver und Transportwege zusammen (`services/frontend/otel_gateway.py`,
`services/frontend/app.py`):

- **`accepted_spans`** – Summe von `otelcol_receiver_accepted_spans`: Spans, die
  ein Receiver angenommen hat.
- **`accepted_spans_by_receiver`** – Aufschlüsselung derselben Metrik aus
  `8888/metrics` je `receiver`-Label; das Aggregat `accepted_spans` bleibt die
  Gesamtsumme. Zeilen ohne `receiver`-Label zählen nur ins Aggregat.
- **`refused_spans`** – Summe von `otelcol_receiver_refused_spans`: Spans, die
  ein Receiver abgelehnt hat, statt sie anzunehmen. Die Ablehnung tritt bereits
  am Eingang auf und ist damit unabhängig von den Export-Fehlern.
- **`failed_spans`** – Summe von `otelcol_exporter_send_failed_spans`: Spans, die
  ein Exporter nicht an das Ziel `oteltui` zustellen konnte.
- **`accepted_metric_points`**, **`accepted_log_records`** – Summen von
  `otelcol_receiver_accepted_metric_points` und
  `otelcol_receiver_accepted_log_records`.

`accepted_spans` und `refused_spans` beschreiben damit die Receiver-Ebene,
`accepted_spans_by_receiver` schlüsselt `accepted_spans` zusätzlich nach
Receiver auf, `failed_spans` die Exporter-Ebene. Ein hoher `failed_spans`-Wert
deutet auf eine gestörte Export-Strecke bis `oteltui`, ein hoher
`refused_spans`-Wert auf ein Problem am Collector-Eingang. Werte ungleich `0`
bei `refused_spans` oder `failed_spans` bedeuten Telemetrieverlust.

## Bedienung von `otel-tui` im früheren Stack

```bash
# Stack starten (erzeugt beim ersten Mal lokale Secrets)
scripts/stack-up.sh --init-local-secrets

# Terminal-UI mit den eingehenden Traces, Metriken und Logs oeffnen
podman attach calc-oteltui

# Mit Ctrl-P, Ctrl-Q wieder loesen, ohne den Container zu stoppen
```

`otel-tui` zeigt die Services `calculator-webui-browser`,
`calculator-webui-nginx`, `calculator-frontend` (REST- und MQ-Spans),
`calculator-backend` (gRPC-Servicer und
`calculator.dispatch`), `calculator-add`, `calculator-sub`, `calculator-mul`,
`calculator-div` (jeweils mit `calculator.compute`) und
`calculator-postgresql`. Ein einzelner Trace verbindet Browser, Nginx,
Frontend, Backend, den zuständigen Rechenservice, Datenbank und
den MQ-Consume-Span; Frontend und Backend sind über den Span-Link des
Redis-Streams verbunden. Metriken und Logs aus Anwendungen und Infrastruktur
werden über dieselbe Collector-Pipeline an `oteltui` exportiert.

## E2E-Verifikation ohne offenen Collector-Port (früherer Stack)

`GET /api/health` wird ausschließlich über die WebUI abgefragt und liefert
`collector_healthy` sowie Zähler für angenommene und fehlgeschlagene Spans,
Metrikpunkte und LogRecords. Die Playwright-Suite wartet nach den Berechnungen
kurz auf den `batch`-Prozessor des Collectors und verlangt mindestens einen
angenommenen Span, Metrikpunkt und LogRecord sowie `failed_spans == 0`. Ein
Browser-E2E-Test prüft außerdem, dass pro Interaktion genau ein OTLP-Trace-POST
mit drei Spans derselben Trace-ID erfolgt.
