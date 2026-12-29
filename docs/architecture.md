# Architektur

> **Restart v2:** TASK-60 bis TASK-62 stellen Auth-/Berechnungs-APIs sowie
> WebUI-Assets und Nginx-Konfiguration bereit. Die Komponenten- und
> Datenflussdiagramme beschreiben die Ziel- bzw. frühere vollständige
> Stack-Architektur; Compose-/Container-/Collector-Einbindung und E2E-Prüfung
> stehen in TASK-63 noch aus. Der vorgesehene Hostzugang ist
> `https://localhost:8110`; die Nginx-Konfiguration verwendet intern TLS auf
> `8080` und `stub_status` auf `8081`. `GET /api/health` liefert im aktuellen
> Frontend-Code nur `status` und `db`, nicht die weiter unten beschriebenen
> Collector-Zähler.

## Komponenten

| Dienst | Rolle | Interner Port | Netz |
|---|---|---|---|
| `webui` | Nginx mit statischen Assets; vorgesehener Host-Port `8110` | `8080` (TLS), `8081` (intern) | `edge_net` |
| `frontend` | FastAPI REST-API, gRPC-Client zum Backend, OTel-Gateway, gRPC-Relay | `8000`, `4317` (Relay) | `edge_net`, `core_net` |
| `backend` | FastAPI HTTP-Health und gRPC-Server (`CalculatorService`) mit Async-Worker | `50051` (gRPC), `8001` (HTTP-Health) | `core_net` |
| `calc-add` | Addition per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `calc-sub` | Subtraktion per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `calc-mul` | Multiplikation per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `calc-div` | Division per internem HTTP/JSON-Vertrag | `8002` | `core_net` |
| `db` | PostgreSQL 16.6 mit `pg_otel`, `calculations`, `users` und `sessions` | `5432` | `core_net` |
| `mq` | Redis 7 mit Streams | `6379` | `core_net` |
| `otel-collector` | OTLP-Receiver, Prozessoren, Exporter | `4317`, `4318`, `4319` (`otlp/pg`), `4320` (`otlp/nginx`), `13133`, `8888` | `core_net`, `edge_net` |
| `oteltui` | Terminal-UI für Traces, Metriken und Logs | `4317` | `core_net` |

Die Nginx-Quellkonfiguration ist in TASK-62 vorhanden; ihre Compose-
Einbindung und der Host-Port `8110` sind noch nicht Teil des Restart-v2-
Stacks. In der Zieltopologie ist der `otel-collector` zusätzlich zum
`core_net` Mitglied im `edge_net`, um den nur intern erreichbaren
Nginx-`stub_status` unter
`webui:8081/stub_status` alle 30 s zu scrapen. Nginx bietet diesen Endpunkt auf
einem zweiten Listener an; der Port `8081` wird nicht am Host veröffentlicht.

Der Collector bietet vier OTLP-Eingänge: gRPC `4317` und HTTP `4318`
terminieren TLS und verlangen ein OIDC-Token; der bewusst unauthentifizierte
HTTP-Eingang `otlp/pg` auf `4319` dient ausschließlich der DB-Telemetrie von
`pg_otel`, das keine kurzlebigen Tokens erneuern kann. Analog ist `otlp/nginx`
auf `4320` ein unauthentifizierter gRPC-Eingang ohne TLS, der nur in der
Traces-Pipeline hängt: Der OTel-Exporter der Nginx-Seite sendet gRPC an
`frontend:4317`; das Frontend betreibt dort ein transparentes TCP-Relay ohne
TLS und Token, das die Verbindung an `otel-collector:4320` weiterleitet
(Listen-Port `4317`, Ziel-Default `4320`; `services/frontend/config.py`,
`services/shared/otel.py`). Die Container-Ports `4319` und `4320` sind nie am
Host veröffentlicht; erreichbar sind sie aus `core_net` und – weil der Collector
auch im `edge_net` hängt – technisch auch aus `edge_net`
([Sicherheit](security.md),
[ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md)). Hinzu kommen der
Healthcheck auf `13133` und die Collector-Selbstmetriken auf `8888`. Details
stehen in [Observability](observability.md).

## Architekturzeichnungen

Das folgende Diagramm zeigt die Zieltopologie, Netze, Dienste und den
vorgesehenen Host-Port. Der aktuelle Restart-v2-Stack ist noch nicht integriert.
`frontend` und `otel-collector` sind in der Zieltopologie Mitglieder beider
Netze; alle übrigen Dienste gehören jeweils einem Netz an. Nur `webui` soll
den Host-Port `8110` auf Loopback veröffentlichen und intern auf Nginx-Port
`8080` (TLS) abbilden.

```mermaid
flowchart LR
    subgraph host["Host"]
        browser["Browser"]
    end
    subgraph edge_net["edge_net"]
        webui["webui (Nginx)<br/>8080 · 8081 intern"]
    end
    subgraph core_net["core_net"]
        frontend["frontend<br/>8000 · 4317 Relay<br/>(auch edge_net)"]
        backend["backend<br/>50051 gRPC · 8001 Health"]
        calcops["calc-add · calc-sub<br/>calc-mul · calc-div<br/>8002"]
        db["db (PostgreSQL)<br/>5432"]
        mq["mq (Redis)<br/>6379"]
        collector["otel-collector<br/>4317/4318 TLS+OIDC<br/>4319 otlp/pg · 4320 otlp/nginx<br/>8888 · 13133<br/>(auch edge_net)"]
        oteltui["oteltui<br/>4317"]
    end
    browser -->|"https://localhost:8110<br/>vorgesehen, Loopback (TASK-63)"| webui
    webui -->|"8000"| frontend
    webui -->|"OTLP/gRPC 4317"| frontend
    frontend -->|"TCP-Relay 4320"| collector
    collector -->|"Scrape 8081/stub_status"| webui
    frontend -->|"gRPC 50051"| backend
    frontend -->|"Session, Historie"| db
    frontend -->|"XREAD"| mq
    backend -->|"HTTP/JSON 8002"| calcops
    backend -->|"INSERT"| db
    backend -->|"XADD"| mq
    db -->|"OTLP/HTTP 4319"| collector
    frontend -->|"OTLP 4317"| collector
    backend -->|"OTLP 4317"| collector
    calcops -->|"OTLP 4317"| collector
    collector -->|"OTLP 4317"| oteltui
```

## Datenfluss

1. Die WebUI sendet `POST /api/calculate` als JSON an das `frontend`.
2. Das `frontend` validiert, vergibt eine `calculation_id` (UUIDv4) und übergibt
   den Auftrag per gRPC (`CalculatorService.SubmitCalculation`) an das
   `backend`.
3. Das `backend` nimmt den Auftrag an und antwortet mit
   `status="accepted"`; der Worker führt ihn asynchron aus. Standardmäßig
   begrenzt ein Semaphore die gleichzeitige Ausführung auf 16 Tasks. `WORKER_MAX_CONCURRENCY` kann diesen
   Wert konfigurieren. Die Zahl angenommener, noch laufender Tasks ist durch
   `WORKER_MAX_PENDING` begrenzt und beträgt standardmäßig 128.
4. Der Worker leitet die Berechnung je nach Operator per HTTP/JSON an den
   passenden Dienst (`calc-add`, `calc-sub`, `calc-mul` oder `calc-div`) weiter.
   Der Dienst berechnet mit dem gemeinsamen `Decimal`-Kern und liefert einen
   formatierten Ergebnis-String zurück.
5. Bei erfolgreicher Antwort persistiert der Worker zuerst in PostgreSQL
   (`INSERT ... RETURNING created_at`) und stellt das Ergebnis **danach** in
   Redis Streams bereit (`XADD calc:result:<calculation_id>` mit `EXPIRE 60`).
   `XADD` und `EXPIRE` laufen gemeinsam in einer transaktionalen
   Redis-Pipeline (`MULTI`/`EXEC`) und damit atomar in einem Round-Trip
   ([Observability](observability.md#laufzeitoptimierungen-im-früheren-stack)).
6. Das `frontend` wartet mit `XREAD COUNT 1 BLOCK 5000 STREAMS ... 0-0` auf das
   Ergebnis und gibt es an die WebUI zurück.
7. Für den unteren UI-Bereich liest das `frontend` die Historie direkt aus
   PostgreSQL, sortiert nach `created_at DESC, id DESC`. Ein `user` sieht die
   neuesten zehn eigenen Einträge; ein `admin` sieht die Union der neuesten
   zehn Einträge je Nutzer, insgesamt höchstens 30 Zeilen. Der Einzelabruf
   `GET /api/results/{id}` folgt den Eigentümer- und Sichtbarkeitsregeln:
   Fremde `done`- und `error`-Einträge liest nur `admin`, fremde
   `timeout`-Einträge auch `admin` nicht. Details:
   [Auth](auth.md#rollen-und-leseregeln-für-die-historie).

Schlägt die Berechnung oder der Dispatch fehl, wird kein Datensatz angelegt und
kein Erfolgsereignis veröffentlicht; der Worker schreibt ein
`status="error"`-Event in den Stream. Ein Fehler beim Datenbank-Write nach der
gRPC-Bestätigung führt ebenfalls zum Fehler-Event. Das `frontend` antwortet
jeweils mit `502 Bad Gateway`. Die Reihenfolge für erfolgreiche Ergebnisse
bleibt Berechnung, Datenbank-Insert und danach MQ-Publish.

Drei verschiedene `status`-Begriffe sind zu unterscheiden: Die DB-Spalte
`calculations.status` (PostgreSQL) erlaubt `done`, `error` und `timeout`, wird
aber derzeit nur mit `done` belegt ([Datenmodell](#datenmodell)). Das
`status`-Feld im Redis-Stream ist `ok` oder `error`
(`services/backend/mq_publisher.py`) und sagt dem Frontend, ob ein Ergebnis
oder ein Fehler folgt. Die synchrone gRPC-Antwort bestätigt die Annahme
schließlich mit `status="accepted"`
(`services/backend/app.py`, `services/shared/proto/calculator.proto`).

Ist die Warteschlange des Workers voll, nimmt das `backend` den gRPC-Auftrag
nicht an und antwortet mit dem gRPC-Status `UNAVAILABLE` samt
`RetryInfo`-Detail von 5 Sekunden. Das `frontend` bildet das auf HTTP `503` ab
und setzt den `Retry-After`-Header aus der `RetryInfo`; fehlt sie, gilt ein
Fallback von 5 s.

### Idempotenz und Teilfehler

Die Berechnungskette ist weder idempotent noch atomar; ein Ergebnis erreicht den
Aufrufer höchstens einmal.

- **Kein Idempotency-Key:** Das `frontend` erzeugt die `calculation_id` pro
  Anfrage neu (`uuid4()`, `services/frontend/app.py`). Ein wiederholter
  `POST /api/calculate` – etwa nach einem `504` – ist ein neuer Auftrag mit
  neuer UUID, neuer DB-Zeile und neuem Stream. Die `UNIQUE`-Bedingung auf
  `calculations.calculation_id` dedupliziert nur exakt dieselbe UUID, nicht
  dieselbe Rechnung.
- **Reihenfolge DB vor MQ:** Der Worker persistiert zuerst
  (`INSERT ... RETURNING created_at`) und veröffentlicht danach
  (`services/backend/worker.py`). Ein Erfolgsereignis existiert daher nur für
  bereits gespeicherte Ergebnisse.
- **`504` trotz gespeichertem Ergebnis:** Das `frontend` wartet `MQ_TIMEOUT_MS`
  (Default 5000 ms, `services/frontend/config.py`) auf das `XREAD` und
  antwortet danach mit `504`. Der Worker läuft weiter: Ein später persistiertes
  und veröffentlichtes Ergebnis erscheint in der Historie, der Stream-Eintrag
  verfällt nach 60 s ungelesen, weil der Schlüssel pro Anfrage eindeutig ist.
  Der Aufrufer sieht den Fehler, die Rechnung ist dennoch ausgeführt.
- **Teilfehler nach dem Insert:** Schlägt nur die Veröffentlichung fehl,
  protokolliert der Worker den Fehler und veröffentlicht kein Fehlerereignis;
  das `frontend` läuft in den `504`. Ebenso hinterlässt ein Abbruch zwischen
  Insert und Publish eine DB-Zeile ohne Stream-Eintrag. Schlägt der Insert
  fehl, veröffentlicht der Worker `status="error"`, und das `frontend`
  antwortet sofort mit `502`.
- **Ein Eintrag pro Schlüssel:** `XADD ... MAXLEN 1` und `XREAD COUNT 1` ab
  `0-0` liefern genau einen Eintrag. Meldet ein zweiter Auftrag mit derselben
  UUID – nur über die gRPC-Schnittstelle direkt möglich – einen Fehler, kann
  sein Eintrag einen bereits veröffentlichten Erfolg überschreiben; das
  `frontend` meldet dann `502`, obwohl die Berechnung gespeichert ist.
- **`XADD` und `EXPIRE` atomar:** Beide laufen in einer transaktionalen
  Pipeline (`pipeline(transaction=True)`, `MULTI`/`EXEC`). Entweder werden
  Eintrag und Ablaufzeit gemeinsam übernommen, oder beide bleiben aus; ein
  Eintrag ohne TTL kann dadurch nicht entstehen. Schlägt die Transaktion fehl,
  erhält der Aufrufer den `504`.

Für den Aufrufer ergibt sich daraus eine Höchstens-einmal-Zustellung: Ein
Ergebnis kommt an oder nicht, aber nie zweimal, und ein `504` schließt eine
erfolgreiche Ausführung nicht aus. Nach einem `504` ist die Historie
(`GET /api/history`) bzw. der Einzelabruf (`GET /api/results/{id}`) in
PostgreSQL die verlässlichere Quelle als die Stream-Antwort.

### Datenflussdiagramm

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant N as Nginx (webui)
    participant F as frontend
    participant K as backend
    participant C as calc-*
    participant D as PostgreSQL
    participant R as Redis Streams
    B->>N: POST /api/calculate (Session + CSRF)
    N->>F: POST /api/calculate
    F->>F: validieren, calculation_id (UUIDv4)
    F->>K: gRPC SubmitCalculation (Bearer aud=backend)
    K-->>F: accepted
    K->>C: POST /compute (HTTP/JSON)
    C-->>K: formatierter Ergebnis-String
    K->>D: INSERT ... RETURNING created_at
    K->>R: XADD calc:result:&lt;id&gt; + EXPIRE 60 (Pipeline)
    F->>R: XREAD COUNT 1 BLOCK 5000
    R-->>F: Ergebnis
    F-->>N: JSON-Antwort
    N-->>B: Ergebnis anzeigen
    B->>N: GET /api/history
    N->>F: GET /api/history
    F->>D: SELECT ... rollenabhängig, ORDER BY created_at DESC, id DESC
    D-->>F: Zeilen
    F-->>N: JSON
    N-->>B: Historie rendern
```

<a id="soap-11-intern"></a>

## gRPC (intern)

- Endpunkt: `backend:50051` (gRPC über HTTP/2, intern ohne TLS; der Port ist
  nur im `core_net` exponiert); das `frontend` nutzt ihn über
  `BACKEND_GRPC_TARGET` (Default `backend:50051`)
- Service: `calculator.CalculatorService`, RPC `SubmitCalculation`
- Vertrag: `services/shared/proto/calculator.proto`
- Request: `calculation_id`, `operand_a`, `operator` und `operand_b` als
  Strings
- Response: `calculation_id` und `status` (`accepted`)
- Auth: Bearer-Token in der gRPC-Metadata `authorization` (`aud=backend`,
  Rollen `admin`/`user`); standardmäßig prüft `JwksAuthValidator` das Token
  gegen die JWKS. `AUTH_JWKS_URL` und `AUTH_ISSUER` konfigurieren JWKS-Endpunkt
  und erwarteten Issuer (Defaults: `http://frontend:8000/auth/jwks` und
  `http://frontend:8000`). Die App lädt die JWKS nicht beim Start vor; der
  Abruf erfolgt bei der ersten Token-Prüfung. Ein Auth-Validator kann injiziert
  werden.
- Health: `GET http://backend:8001/healthz` (HTTP, getrennt vom gRPC-Port).
  `create_backend_app` prüft PostgreSQL und Redis parallel und antwortet mit
  HTTP `200`, wenn beide erreichbar sind, sonst mit `503`.

Ungültige Eingaben liefern den gRPC-Status `INVALID_ARGUMENT`. Das `frontend`
bildet die Statuscodes wie folgt ab:

- **`INVALID_ARGUMENT`:** `HTTP 422` mit der Fehlermeldung in `detail`.
- **`UNAUTHENTICATED`/`PERMISSION_DENIED`:** HTTP `502` mit sprechendem
  `detail`, denn ein abgelehntes Dienst-Token ist kein Eingabefehler des
  Browsers.
- **`UNAVAILABLE`/`DEADLINE_EXCEEDED` (auch Überlast):** `HTTP 503` mit dem
  `Retry-After` aus der `RetryInfo` des Backends (Fallback 5 s, wenn sie
  fehlt).
- **`INTERNAL` sowie Transport- oder Protokollfehler:** `HTTP 502`.

## WebUI und Nginx (TASK-62)

`services/webui/static/` enthält HTML, CSS und JavaScript für Login,
Berechnung, Verlauf und eine Admin-Ansicht. Nach erfolgreicher Session-Prüfung
lädt die UI den Verlauf und für Admins auch die Nutzerliste. Admin-Nutzerzeilen
bieten Rollenwechsel, Aktivieren/Deaktivieren und Löschen; das Formular legt
Nutzer an. Zustandsändernde Browseraufrufe übernehmen den `calc_csrf`-Cookie
als `X-CSRF-Token`. Bei Division durch Null wird die Berechnungsschaltfläche
bereits bei Änderung von Operand oder Operator deaktiviert; die Submit-
Verarbeitung prüft den Divisor zusätzlich.

Die Nginx-Konfiguration lauscht intern mit TLS auf `8080`; Zertifikat und
Schlüssel werden unter `/etc/nginx/tls/server.crt` und
`/etc/nginx/tls/server.key` erwartet. `/api/` und die exakten Pfade
`/otel/v1/traces`, `/otel/v1/metrics` und `/otel/v1/logs` werden an das
Frontend weitergeleitet. `/auth/*` sowie nicht registrierte `/otel/*`-Pfade
antworten mit `404`. Die drei OTLP-Pfade akzeptieren nur POST, begrenzen den
Request-Body auf 256 KiB und teilen sich ein Rate-Limit. `8081` bietet intern
nur `stub_status`; andere Pfade antworten dort mit `404`.

Nginx setzt Security-Header einschließlich CSP, fügt den Trace-Kontext per
`sub_filter` in die HTML-Meta-Angabe ein und schaltet Tracing für statische
Assets und OTLP-Ingest aus. `apiFetch` hängt den Trace-Kontext aus der
HTML-Meta-Angabe an Browser-API-Aufrufe. Nach einer Berechnung exportiert die
UI einen Browser-Span, einen Metrik-Datenpunkt und ein LogRecord mit
`traceId`/`spanId`; fehlgeschlagene Exporte blockieren die UI nicht.
Compose-/Container- und Collector-Einbindung bleiben TASK-63; nähere
Statusangaben stehen in
[`auth.md`](auth.md#umsetzungsstand) und
[`observability.md`](observability.md).

## API-Versionierung und Stabilität

Die HTTP-Verträge tragen derzeit kein gemeinsames Versions-Präfix:

- **Browser-API (`frontend`):** `/api/*` ist unversioniert.
- **Token-Endpunkte (`frontend`):** `/auth/jwks`, `/auth/workload-token` und
  `/auth/token-exchange` sind unversioniert. Sie sind rein interne Endpunkte
  des Compose-Netzes: `webui` (nginx) proxyt ausschließlich `/api/*` und die
  drei OTLP-Signalpfade, nicht `/auth/*` (`services/webui/nginx.conf`).
- **OTLP-Proxy:** `/otel/v1/traces`, `/otel/v1/metrics` und `/otel/v1/logs`
  tragen die OTLP-Protokollversion `v1` im Pfad.
- **gRPC (`frontend` → `backend`):** Der Service
  `calculator.CalculatorService` mit dem RPC `SubmitCalculation` ist
  unversioniert; der Vertrag liegt in
  `services/shared/proto/calculator.proto`.
- **CalcOps REST:** `/compute` ist unversioniert.

**Stabilitätsversprechen:** Es gibt keinen separaten externen API-Konsumenten;
SPA, Frontend, Backend, calcops und Collector werden gemeinsam aus demselben
Stack ausgeliefert. Maßgeblich ist daher die Version des Gesamtprojekts und
nicht eine Version je Pfad: Das Projekt folgt Semantic Versioning
([Workflow](workflow.md#versionierung)) und dokumentiert Änderungen in
[`CHANGELOG.md`](../CHANGELOG.md). Solange die Projektversion `0.x` ist, kann
ein MINOR-Release inkompatible Änderungen enthalten; ab `1.0` gelten
inkompatible Änderungen als MAJOR. Eine Pfad-Version wie `/api/v2` für den
parallelen Betrieb mehrerer API-Stände ist derzeit nicht eingeführt.

**Metadaten der Dienste:** `pyproject.toml` führt die Projektversion `0.1.0`.
Die FastAPI-Anwendungen setzen `version` uneinheitlich: `backend` und
`calcops` jeweils `1.0.0`, das `frontend` gar nicht. Diese Angabe erscheint
nur in der OpenAPI-Beschreibung und ist nicht Teil des Wire-Vertrags; eine
Vereinheitlichung steht aus.

## Fehlerhüllen je Schnittstelle

Die Tabelle fasst die Fehlerhüllen der Schnittstellen im umgesetzten Stand
zusammen.

| Schnittstelle | Fehlerhülle | Konvention |
|---|---|---|
| Frontend Web-API (Browser, `/api/*`) | `{"detail": "<Text>"}`; Request-Validierung `422 {"detail": [{"loc", "msg", "type"}, ...]}` | FastAPI-Standard; `401` mit `WWW-Authenticate: Session`; Berechnungsfehler werden gemäß gRPC-/Redis-Abbildung behandelt; Einzelabrufe liefern bei nicht vorhandenem, fremdem oder verborgenem Eintrag einheitlich `404`. |
| Token-Endpunkte (`/auth/workload-token`, `/auth/token-exchange`) | `{"error": "<code>", "error_description": "<deutsch>"}` (RFC 6749 §5.2); Erfolg ist die OAuth-Token-Antwort | `error_description` ist optional; auch Fehler tragen `Cache-Control: no-store` und `Pragma: no-cache`; `401 invalid_client` am Workload-Endpunkt trägt `WWW-Authenticate: Bearer`. |
| CalcOps REST (intern) | `{"error": {"code": "<CODE>", "detail": "<deutsch>"}}` | Einheitliche Hülle für `400`, `401`, `403` und `422`; `401` trägt zusätzlich `WWW-Authenticate: Bearer`. |
| Backend gRPC (intern) | gRPC-Status (`INVALID_ARGUMENT`, `UNAUTHENTICATED`, `PERMISSION_DENIED`, `UNAVAILABLE`, `INTERNAL`, …) mit `details` | Das Frontend bildet `INVALID_ARGUMENT` auf `HTTP 422` ab, `UNAVAILABLE`/`DEADLINE_EXCEEDED` auf `503` mit `Retry-After` aus der `RetryInfo` (Fallback 5 s, mindestens 1 s) und andere gRPC-, Transport- oder Protokollfehler auf `502`. |
| Redis-Ergebnisabruf | Erfolgsantwort mit Berechnungsdaten | Kein Ergebnis innerhalb von `MQ_TIMEOUT_MS` führt zu `504`; Redis-, Parse- und Fehlerereignisse zu `502`. |
| OTLP-Proxy (`/otel/v1/{traces,metrics,logs}`) | Collector-Antwort unverändert mit Status, Body und `Content-Encoding` | Eigene Fehler nutzen `detail`: `400` (ungültiger `Content-Length`), `413` (Größenlimit), `415` (Content-Type), `429` (Mint-Limit, mit `Retry-After`) und `502` (Collector nicht erreichbar). Nicht registrierte Pfade antworten `404`, nicht unterstützte Methoden auf den drei POST-Routen `405`. |

## Datenmodell

Das effektive Schema der Historientabelle nach den Migrationen
(`services/db/migrations/000_calculations_base.sql`,
`services/db/migrations/001_calculations_owner_status.sql`,
`services/db/migrations/003_calculations_owner_not_null.sql`):

```sql
CREATE TABLE IF NOT EXISTS calculations (
    id BIGSERIAL PRIMARY KEY,
    calculation_id UUID NOT NULL UNIQUE,
    operand_a NUMERIC(24, 10) NOT NULL,
    operator VARCHAR(1) NOT NULL CHECK (operator IN ('+', '-', '*', '/')),
    operand_b NUMERIC(24, 10) NOT NULL,
    result NUMERIC(36, 10) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    owner_sub TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'done',
    CONSTRAINT chk_no_div_zero CHECK (NOT (operator = '/' AND operand_b = 0)),
    CONSTRAINT chk_calculations_status CHECK (status IN ('done', 'error', 'timeout'))
);
```

`owner_sub` ist der autoritative Eigentümer, `owner_name` dient der Anzeige.
`status` ist derzeit nur reserviert: Der CHECK erlaubt `done`, `error` und
`timeout`, geschrieben wird aber ausschließlich `done` (der Insert nennt die
Spalte nicht und nutzt den DEFAULT; Fehler und Timeouts erzeugen bewusst keine
DB-Zeile, siehe [Datenfluss](#datenfluss)). Ein absteigender Index
beschleunigt den Verlaufsabruf: `(owner_sub, created_at DESC, id DESC)` für die
Abfragen je Nutzer. Den früheren Index `(created_at DESC, id DESC)` für die
allgemeine Sortierung entfernt
`services/db/migrations/004_drop_calculations_created_at_index.sql` als
ungenutzt.

Die Tabellen `users` (lokaler Benutzer-Store mit Argon2id-Hashes und Rollen
`admin`/`user`) und `sessions` (nur der Hash der Session-ID, `csrf_secret`,
`expires_at`, `last_seen`) legt
`services/db/migrations/002_users_and_sessions.sql` an. Details:
[Auth](auth.md#datenmodell).

## Persistenz und Backup

Die PostgreSQL-Daten von `db` liegen im benannten Volume `calc_pgdata`
(gemountet auf `/var/lib/postgresql/data`, `podman-compose.yml`). Es ist die
einzige dauerhafte Kopie von Nutzerkonten, Sessions und Rechenhistorie: Ein
Verlust löscht alle drei. `mq` (Redis) hält dagegen keinen zu erhaltenden
Zustand; es läuft ohne Persistenz (`--save "" --appendonly no`).

Ein automatisierter Backup- und Restore-Mechanismus ist bewusst nicht Teil des
Compose-Stacks: Das Projekt ist ein Entwicklungs-Setup, und ein Backup-Dienst
wäre eine zusätzliche Zustandskomponente ohne eigene Testabdeckung. Für ein
manuelles Backup dienen `pg_dump`/`pg_restore` gegen den laufenden
`db`-Container:

```bash
# Container-Namen des db-Dienstes ermitteln
podman ps --filter name=db --format '{{.Names}}'

# Backup im Custom-Format; die Zugangsdaten liest pg_dump aus der Container-Umgebung
mkdir -p tmp/backup
podman exec <db-container> sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
  > tmp/backup/calc.dump

# Restore in den laufenden db-Container (--clean überschreibt bestehende Objekte)
podman exec -i <db-container> sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' \
  < tmp/backup/calc.dump
```

`<db-container>` ist der zuvor ermittelte Containername; `tmp/` ist
git-ignoriert.

**Risiko:** `scripts/stack-down.sh --volumes` entfernt das Volume
(`podman-compose down -v`), ebenso ein `podman volume rm`. Ohne vorheriges
Backup gehen damit Nutzer, Sessions und Historie unwiederbringlich verloren.
Ein Abbau ohne `--volumes` lässt das Volume bestehen.

## Laufzeit und Readiness

Der `asyncpg`-Pool verwendet `reset_stateless_pg_connection`: Eine Verbindung
wird nur bei tatsächlich offener Transaktion mit `ROLLBACK` zurückgesetzt.
Für die zustandslosen Projektabfragen entsteht beim normalen Zurücklegen kein
zusätzlicher SQL-Round-Trip.

Im aktuellen Restart-v2-Frontend prüft `GET /api/health` nur die Datenbank
und liefert `status` sowie `db`; bei nicht erreichbarer Datenbank antwortet es
mit `503`. Redis- und Collector-Prüfungen sowie Felder wie `mq`,
`collector_healthy`, `accepted_spans`, `failed_spans`,
`accepted_metric_points` und `accepted_log_records` gehören zur früheren
Stack-Implementierung und sind in Restart v2 offen (TASK-63).

## Observability-Datenfluss

Die Nginx-Konfiguration enthält Exporter- und Trace-Einstellungen und
adressiert den Exporter an `frontend:4317`; die Annahme der Nginx-Telemetrie
durch Relay und Collector ist erst mit TASK-63 integriert. Sie schaltet
Nginx-Tracing und Trace-Kontext-Verarbeitung für OTLP-Ingest ab. Browser-API-
Aufrufe propagieren den im HTML injizierten `traceparent`. Nach Berechnungen
sendet die UI einen Browser-Span sowie je einen OTLP-Metrik-Datenpunkt und ein
LogRecord mit derselben `traceId` und `spanId`. Die tatsächliche Zustellung
über das Frontend-Gateway an den Collector ist erst mit TASK-63 integriert.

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
Operandenvalidierung `parse_operand`, die gRPC-Protokolldefinition samt
generierter Stubs sowie OTel-Helfer. `frontend`, `backend` und die
calcops-Services teilen diese Logik, damit Validierung, Formatierung und
Serialisierung identisch sind.

## Entscheidungen

- [`ADR-001`](adr/ADR-001-stack-redis-streams.md) — Redis Streams statt AMQP/NATS.
- [`ADR-002`](adr/ADR-002-soap-frontend-backend.md) — SOAP 1.1 zwischen
  `frontend` und `backend` (abgelöst durch
  [`ADR-013`](adr/ADR-013-grpc-statt-soap.md)).
- [`ADR-003`](adr/ADR-003-single-port-otel-gateway.md) — Single-Port-Expose mit
  internem OTel-Gateway (teilweise abgelöst durch
  [`ADR-012`](adr/ADR-012-collector-edge-net-and-otlp-tls.md)).
- [`ADR-004`](adr/ADR-004-otel-mcp-debug-exporter.md) — schaltbarer Debug-Exporter
  für `otel-mcp`.
- [`ADR-005`](adr/ADR-005-pg-otel-and-full-otlp-signals.md) — PostgreSQL-OTel-
  Integration und OTLP-Traces, -Metriken und -Logs (teilweise abgelöst durch
  [`ADR-012`](adr/ADR-012-collector-edge-net-and-otlp-tls.md)).
- [`ADR-006`](adr/ADR-006-berechnungs-microservices.md) —
  Berechnungs-Microservices für die Grundrechenarten.
- [`ADR-007`](adr/ADR-007-oeffentliches-github-repository.md) — öffentliches
  GitHub-Repository für die Veröffentlichung.
- [`ADR-008`](adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md) —
  GitHub-Security-Automatisierung und PR-Veröffentlichung.
- [`ADR-009`](adr/ADR-009-lokale-session-auth-und-token-aussteller.md) — lokale
  Session-Auth im BFF und lokaler RS256-Token-Aussteller.
- [`ADR-010`](adr/ADR-010-session-store-postgresql.md) — Session-Store in
  PostgreSQL.
- [`ADR-011`](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md) — eigene
  `users`-Tabelle und Admin-Verwaltung.
- [`ADR-012`](adr/ADR-012-collector-edge-net-and-otlp-tls.md) — Collector in
  `edge_net`, OTLP mit TLS und OIDC.
- [`ADR-013`](adr/ADR-013-grpc-statt-soap.md) — gRPC statt SOAP zwischen
  `frontend` und `backend` (löst
  [`ADR-002`](adr/ADR-002-soap-frontend-backend.md) ab).

Die vollständige Liste mit Status und Datum steht in
[`adr/index.md`](adr/index.md).
