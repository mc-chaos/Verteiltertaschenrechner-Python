# Sicherheit

## Leitlinien

Angaben zu Netzmitgliedschaften, Container-Härtung und Host-Portbindung
beschreiben die frühere vollständige Stack-Integration beziehungsweise die
Zieltopologie. Der Restart-v2-Compose-/Container-Stack wird erst in TASK-63
eingebunden.

1. **Minimale Exposition:** Der vorgesehene Hostzugang der WebUI ist
   `https://localhost:8110` (`WEBUI_PORT`, Standard `8110`); Nginx verwendet
   intern TLS auf Port `8080`. Die Restart-v2-Compose-/Container-Einbindung
   dieses Ports folgt in TASK-63. Der optionale Host-Port `4319` gehört zum
   Debug-Werkzeug `otel-mcp` und nicht zur Anwendungstopologie; er ist nicht zu
   verwechseln mit dem Container-Port `4319` des Collector-Receivers `otlp/pg`
   und separat dokumentiert
   ([ADR-004](adr/ADR-004-otel-mcp-debug-exporter.md)). `frontend`, `backend`, `calc-add`,
   `calc-sub`, `calc-mul`, `calc-div`, `db`, `mq`, `otel-collector` und
   `oteltui` sind nur intern erreichbar. Die vier calcops-Dienste erhalten
   keinen Host-Port.
2. **Netzsegmentierung:** `edge_net` enthält `webui`, `frontend` und den
   `otel-collector`; dessen Mitgliedschaft dient ausschließlich dem Scraping des
   internen Nginx-`stub_status`. `core_net` enthält `frontend`, `backend`,
   `calc-add`, `calc-sub`, `calc-mul`, `calc-div`, `db`, `mq`, `otel-collector`
   und `oteltui`.
3. **Secrets:** Keine Secrets und keine rohen IP-Adressen im Repository.
   Versioniert wird nur `config/env-template` mit Platzhaltern. Lokale Werte
   stehen in der git-ignorierten Datei `config/local-secrets.conf`.
4. **Binärer interner Vertrag:** Der Aufruf zwischen `frontend` und `backend`
   nutzt gRPC mit protobuf statt XML-Envelopes. Eine XML-Parsing-Härtung ist
   damit entfallen; Eingaben validiert das Backend weiterhin über die
   Pydantic-Modelle in `services/shared/models.py`
   ([ADR-013](adr/ADR-013-grpc-statt-soap.md)).
5. **Keine lokalen LLM-Ordner im Git:** `.claude/` und `.cursor/` sind
   ignoriert. Von `.opencode/` wird ausschließlich die projektlokale
   oh-my-opencode-Konfiguration versioniert (`.opencode/oh-my-opencode-slim.json`
   und `.opencode/oh-my-opencode-slim/`); alle übrigen Inhalte bleiben
   ignoriert. Die Schreibhoheit liegt bei `warden`
   ([workflow.md](workflow.md#schreibhoheit)).

Die TASK-62-Nginx-Konfiguration stellt `stub_status` auf dem zweiten Listener
`8081` unter `location = /stub_status` bereit; alle anderen Pfade auf diesem
Listener antworten mit `404`. Dass `8081` nicht am Host veröffentlicht wird,
muss der Compose-Stack in TASK-63 sicherstellen. Die Mitgliedschaft des
`otel-collector` im `edge_net` dient in der Zieltopologie dem Scraping dieses
Endpunkts.

## Container-Härtung im früheren Stack

Die folgende Härtung stammt aus der früheren Stack-Integration; für
Restart v2 sind Image, Container-Runtime und Compose-Einbindung noch TASK-63.
Die Härtung war dienstspezifisch konfiguriert:

- `webui`, `frontend` und `backend` verwenden ein schreibgeschütztes Root-
  Dateisystem mit `/tmp` als `tmpfs`, verwerfen alle Linux-Capabilities und
  setzen `no-new-privileges`.
- `calc-add`, `calc-sub`, `calc-mul` und `calc-div` verwenden dieselbe Härtung
  wie das Backend: schreibgeschütztes Root-Dateisystem, `/tmp` als `tmpfs`,
  alle Capabilities verworfen und `no-new-privileges`.
- `mq` und `oteltui` verwenden ebenfalls ein schreibgeschütztes Root-
  Dateisystem, `/tmp` als `tmpfs` und `no-new-privileges`; `oteltui` verwirft
  zusätzlich alle Capabilities.
- `otel-collector` verwendet ein schreibgeschütztes Root-Dateisystem, verwirft
  alle Capabilities und setzt `no-new-privileges`.
- `db` setzt `no-new-privileges`.
- Es werden keine `:latest`-Tags verwendet. Die Bind-Mounts von Dienstdateien
  tragen das SELinux-Label `:Z`; die schreibgeschützten `/certs`-Mounts
  (`./tmp/otlp-tls/ca:/certs:ro` für die Sender,
  `./tmp/otlp-tls/server:/certs:ro` für den Collector) nicht. Für sie setzt
  `scripts/stack-up.sh` best effort per `chcon` das Label `container_file_t`.
  Der CA-Privatschlüssel (`ca.key`) liegt host-only unter
  `tmp/otlp-tls-private/` (chmod 700) und wird nicht gemountet.
- `db`, `mq`, `frontend`, `backend` und die vier calcops-Dienste (`calc-add`,
  `calc-sub`, `calc-mul`, `calc-div`) haben Compose-Healthchecks. `webui`
  stellt außerdem `/healthz` bereit.

Die frühere Stack-Integration verwendete ein unprivilegiertes Nginx-Image
(`1.27.5-alpine-otel`). TASK-62 stellt die Nginx-Konfiguration bereit,
`server_tokens off` ist gesetzt; Container-Image und Einbindung gehören zu
TASK-63.

Die TASK-62-Nginx-Konfiguration setzt TLS 1.2/1.3 voraus und erwartet
Zertifikat und Schlüssel unter `/etc/nginx/tls/server.crt` und
`/etc/nginx/tls/server.key`. Sie setzt `X-Content-Type-Options`,
`X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy` und eine CSP mit
same-origin-Ressourcen, ohne Objekt-Einbettung und ohne Frame-Einbettung.
Bei API- und OTLP-Proxy-Aufrufen setzt Nginx `X-Forwarded-For` auf
`$remote_addr` und `X-Forwarded-Proto` auf `$scheme`; die Verwendung dieser
Werte zur Client-Adressauflösung im Frontend ist damit nicht belegt.
Bereitstellung und Mount der Zertifikate sowie die Portveröffentlichung sind
Teil der noch offenen TASK-63-Integration.

Die eigenen `frontend`-, `backend`- und calcops-Images laufen mit UID `10001`;
`webui` läuft mit UID `101`. Der `otel-collector` wird in `podman-compose.yml`
explizit mit `user: "10001:10001"` gestartet.

## API-Rate-Limit

Die TASK-62-Nginx-Konfiguration setzt die Gateway-Grenzen um; ihre
Compose-/Container-Einbindung steht noch in TASK-63 aus. Unabhängig davon
erzwingt die in TASK-61 implementierte Frontend-API für das
Minting von OTLP-Collector-Tokens ein Limit von 30 Anfragen je 60 Sekunden pro
Nutzer (`429` mit `Retry-After`); Details stehen in
[`auth.md`](auth.md#umgesetzt-task-61).

Das Nginx-Gateway begrenzt Anfragen an `/api/` pro Client-Adresse auf
`30r/s`; ein Burst von 60 Anfragen wird ohne Verzögerung weitergeleitet
(`burst=60 nodelay`). Überschreitungen erhalten HTTP `429`. Dieses Limit
verwendet eine eigene Zone und gilt zusätzlich zum separaten Limit für alle
OTLP-Ingest-Pfade `/otel/v1/traces`, `/otel/v1/metrics` und `/otel/v1/logs`.

## Gehärteter OTLP-Pfad

Die drei Ingest-Pfade `POST /otel/v1/traces`, `POST /otel/v1/metrics` und
`POST /otel/v1/logs` sind auf exakte Methode (`POST`) beschränkt, akzeptieren
jeweils maximal 256 KiB und sind mit `30r/s` sowie `burst=60 nodelay`
rate-limitiert. Das Rate-Limit verwendet eine eigene Zone, die sich alle drei
Signalpfade teilen. Nicht-`POST`-Aufrufe und zu große Payloads werden am
Gateway abgewiesen, bevor sie den Collector erreichen. Für diese Ingest-Pfade
sind Nginx-Tracing und die Verarbeitung des Trace-Kontexts abgeschaltet. Alle
anderen Pfade unter `/otel/` antworten unmittelbar mit HTTP
`404` und fallen weder auf `location /` zurück noch erzeugen sie Nginx-Spans.

Hinweis zu [ADR-003](adr/ADR-003-single-port-otel-gateway.md): Die dort
genannte `405` für falsche Methoden liefert das `frontend` direkt. Am
vorgelagerten Nginx-Gateway (`webui`) beantwortet
`limit_except POST { deny all; }` andere Methoden mit `403`.

Der zusätzliche `otel-mcp`-Trace-Exporter ist standardmäßig deaktiviert und wird
nur bei Bedarf mit `scripts/toggle-otel-debug.sh` zugeschaltet. Er sendet Traces
an den lokalen `otel-mcp`-Dienst; die Aktivierung und Live-Neuladung sind in
[Observability](observability.md#debugging-mit-otel-mcp) beschrieben.

## Secret-Scan

Der `pre-commit`-Hook prüft gestagte Dateien auf private Schlüssel,
bekannte Zugangsschlüssel- und Token-Präfixe sowie auf Zuweisungen mit einem
mindestens zwölf Zeichen langen Wert aus Buchstaben, Ziffern und den Zeichen
`+`, `/`, `=`, `_` oder `-`. Das erfasst auch 32-stellige hexadezimale Werte
bei großgeschriebenen Variablennamen mit den Endungen `PASSWORD`, `SECRET`,
`API_KEY` oder `TOKEN`. Platzhalter in spitzen Klammern und Shell-Variablen wie
`$VAR` oder `${...}` werden von diesem Zuweisungsmuster nicht als echte Werte
erkannt. Ein Treffer bricht den Commit ab.

## Threat Model

Dieser Abschnitt betrachtet die Sicherheit aller Architektur-Bestandteile
übergreifend. Das auth-spezifische Bedrohungsmodell (Assets, Angreifer und
Gegenmaßnahmen für Login, Session und Dienst-Tokens) steht ausführlich in
[auth.md](auth.md#bedrohungsmodell); es wird hier nicht umgeschrieben, sondern
um Netz-, Telemetrie-, Betriebs- und Supply-Chain-Sicht ergänzt. Grundlage sind
[ADR-003](adr/ADR-003-single-port-otel-gateway.md),
[ADR-004](adr/ADR-004-otel-mcp-debug-exporter.md),
[ADR-009](adr/ADR-009-lokale-session-auth-und-token-aussteller.md),
[ADR-010](adr/ADR-010-session-store-postgresql.md),
[ADR-011](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md),
[ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md) und die
[Observability-Dokumentation](observability.md#otlp-authentifizierung).

Die Kategorien der Bedrohungstabelle folgen STRIDE.

### Schutzgüter (Assets)

Die Schutzziele sind Vertraulichkeit (V), Integrität (I) und Verfügbarkeit (A).

| Schutzgut | Schutzziele | Ablage und Zugang |
|---|---|---|
| Benutzerkonten und Sessions | V, I | `users` und `sessions` in PostgreSQL; die rohe Session-ID nur im `HttpOnly`-Cookie, in der DB nur `id_hash` ([ADR-010](adr/ADR-010-session-store-postgresql.md)) |
| Tokens (Browser-Session, CSRF, Workload- und Access-Tokens) | V, I | Session- und CSRF-Cookies im Browser; RS256-JWTs nur zwischen Diensten, kurzlebig und je Audience ([ADR-009](adr/ADR-009-lokale-session-auth-und-token-aussteller.md)) |
| Rechenhistorie (per User) | V, I | `calculations` mit `owner_sub`/`owner_name` in PostgreSQL |
| Secrets | V | `config/local-secrets.conf` (PostgreSQL, Redis, Seed-Passwörter, OTLP-Client); versioniert wird nur `config/env-template` mit Platzhaltern |
| Telemetrie (Traces, Metriken, Logs) | V, I | Collector-Pipeline nach `oteltui`, optional zu `otel-mcp` |
| TLS-Schlüssel | V, I | `tmp/otlp-tls` (nicht versioniert) für die OTLP-Eingänge des Collectors |
| Integrität der Ergebnisse | I | Backend, calcops und DB: serverseitige Validierung, `NUMERIC`-Spalten und CHECK-Constraints |

### Akteure

- **Anonymer Nutzer:** erreicht ohne Anmeldung nur die statische WebUI,
  `/healthz` und die Login-Route; keinen Zugang zu `/api/`-Daten.
- **Eingeloggter `user`:** darf rechnen und die eigenen Historieneinträge
  lesen.
- **`admin`:** verwaltet Konten und liest per Design fremde
  `done`/`error`-Einträge (Union der Historie); `timeout`-Einträge bleiben auch
  für Admin verborgen ([auth.md](auth.md#rollen-und-leseregeln-für-die-historie)).
- **Kompromittierter interner Dienst:** ein Container im `core_net` oder
  `edge_net`, der unter fremder Kontrolle steht; er erreicht benachbarte,
  unauthentifizierte Ports.
- **Angreifer aus dem Host-Loopback:** ein lokaler Prozess auf dem Host, der
  den vorgesehenen WebUI-Port (`https://localhost:8110`) oder den optionalen
  Debug-Host-Port `4319` (`otel-mcp`) erreicht.
- **Supply-Chain-Angreifer:** kompromittiert Images, Python-Pakete oder
  Upstream-Quellen (etwa `pg_otel`) vor dem Bau.
- **Ahnungsloser Fehlbediener:** ändert `LOOPBACK_BIND`/`WEBUI_PORT`,
  aktiviert den Debug-Exporter, setzt schwache lokale Secrets oder falsche
  Dateirechte.

### Trust Boundaries

Die folgende Netz- und Collector-Tabelle beschreibt die frühere vollständige
Stack-Topologie. In Restart v2 sind die WebUI-/Nginx-Quellen vorhanden; die
Compose-/Container-/Collector-Einbindung bleibt TASK-63.

| Grenze | Verlauf | Schutz durch |
|---|---|---|
| Host ↔ `webui` | vorgesehener Loopback-Zugang `https://localhost:8110`; Nginx-intern TLS auf `8080` (Host-Mapping TASK-63) | Loopback-Bindung im Ziel-Stack, Nginx als reiner Proxy, TLS, CSP und Security-Header (`services/webui/nginx.conf`) |
| `webui` (`edge_net`) ↔ `frontend` | `/api/*` und die `/otel/v1/*`-Pfade per Reverse-Proxy; der Nginx-OTel-Exporter sendet gRPC an `frontend:4317` | `frontend` ist die einzige Session- und Token-Autorität; Rate- und Größenlimits am Gateway. Der Relay-Listener auf `4317` ist ein transparenter Klartext-Weiterleiter (kein TLS, kein Token) mit Ziel `otel-collector:4320`, vorgesehen für Nginx im `edge_net` |
| `frontend` ↔ `core_net` | `frontend` liegt in beiden Netzen und ist das kontrollierte Gateway | Netzsegmentierung; Backend, calcops und Collector prüfen Tokens selbst (calcops: `aud=calcops`, Scope `invoke`) |
| Collector | `core_net` und `edge_net`; `4317`/`4318` mit TLS und OIDC, `4319` (`otlp/pg`, Container-Port) und `4320` (`otlp/nginx`, gRPC, nur Traces) ohne Auth und ohne Host-Port (für `pg_otel` bzw. die Nginx-Telemetrie vorgesehen) | OIDC-Authenticator, TLS für die Haupteingänge, keine Host-Ports (`services/otel/otel-collector-config.yaml`) |
| DB/Redis | `db` und `mq` nur im `core_net` | DB-Zugriff der Anwendung als PostgreSQL-Init-Superuser (`POSTGRES_USER`); die einzige eingeschränkte Rolle ist `otel_monitor` (read-only über `pg_monitor`) für die Telemetrie; Redis-Passwort aus der Umgebung, keine Host-Ports |
| `oteltui` | OTLP-Senke im `core_net` | kein Host-Port, gehärteter Container ohne Capabilities |
| `otel-mcp` | Host-Loopback `4319` (Host-Port), nur bei aktivem Debug-Exporter | Loopback-Bindung, standardmäßig deaktivierter Toggle ([ADR-004](adr/ADR-004-otel-mcp-debug-exporter.md)) |

### Bedrohungen (STRIDE)

Die folgenden Laufzeit- und Netzannahmen beziehen sich auf die frühere
vollständige Stack-Topologie; die Restart-v2-Einbindung bleibt TASK-63.

| Kategorie | Bedrohung | Betroffene Komponente | Bestehende Mitigation | Restrisiko |
|---|---|---|---|---|
| Spoofing | Fremde Identität über gefälschte Cookies oder Tokens | `frontend`, `backend` | Opake Session-ID mit serverseitigem Lookup über den Hash; RS256-JWT je Audience, Prüfung von Signatur, `iss`, `exp`, `aud` und `typ=at+jwt` beim Empfänger ([ADR-009](adr/ADR-009-lokale-session-auth-und-token-aussteller.md)) | Gestohlene Cookies/Tokens sind bis zum Ablauf nutzbar; kein mTLS, kein `jti`-Replay-Schutz; ohne TLS fehlt das `Secure`-Attribut |
| Spoofing | Erraten von Zugangsdaten | `frontend` (`POST /api/login`) | Argon2id, einheitliche `401`-Meldung, Login-Limit (5 Versuche/60 s, faktisch global pro Benutzername statt je Client-Adresse, `429` mit `Retry-After`, Reset nach Erfolg), allgemeines Gateway-Limit für `/api/` | Gezielte Sperre eines Kontos durch fremde Fehlversuche möglich; keine Kontosperre ([auth.md](auth.md#restrisiken-und-offene-punkte)); schwache Seed-Passwörter, wenn `config/local-secrets.conf` schwach ist |
| Tampering | Manipulation von Auftrags- oder Ergebnisdaten | `backend`, calcops, `db` | Serverseitige Validierung (`parse_operand`, `Decimal`), `NUMERIC`- und CHECK-Constraints, gRPC/protobuf mit Pydantic-Validierung, Eigentümer aus Token/Session statt Client-Feld, Bearer-Prüfung in calcops (`aud=calcops`, `scope=invoke`) | Ein Akteur im `core_net` kann Telemetrie einspeisen |
| Tampering | Gefälschte Telemetrie | Collector, `oteltui` | `4317`/`4318` mit TLS und OIDC-Authenticator; die Container-Ports `4319` und `4320` ohne Host-Port, `4319` für `pg_otel` im `core_net` und `4320` für die Nginx-Traces vorgesehen | `otlp/pg` auf `4319` und `otlp/nginx` auf `4320` sind unauthentifiziert und lauschen auf allen Interfaces des Collectors; da dieser auch im `edge_net` hängt, sind die Ports nicht wirksam auf das `core_net` beschränkt. Ressourcen-Attribute der Telemetrie sind nicht kryptografisch an den Sender gebunden |
| Tampering | Gefälschte Ressourcen-Attribute in OTLP-Telemetrie | `otel-collector` (`4317`, `4318`), `frontend` | TLS und OIDC-Authenticator auf den Haupteingängen; das Frontend stellt das Workload-Token nur für eingeloggte Sitzungen aus (`aud=otlp-collector`, Scope `otlp.export`) | Der Collector prüft nur die Audience, weder Rolle noch Attribute: Jeder eingeloggte Nutzer kann frei wählbare Ressourcen-Attribute (etwa `service.name`) einspeisen und damit Dashboards und Alarme irreführen. Für Phase 1 akzeptiert; eine Attribut-Allow-List im Collector bleibt Härtungsmaßnahme |
| Tampering | Kompromittierte Images oder Abhängigkeiten (Supply Chain) | alle Dienste | Feste Version-Tags statt `:latest`, `uv.lock`, `pg_otel` aus festgelegtem Commit, `pre-commit`-Secret-Scan, `read_only`-Dateisysteme, Non-Root-UIDs | Keine dokumentierte Signatur- oder SBOM-Prüfung; ein kompromittiertes Upstream-Image oder Paket läuft mit den Rechten des Dienstes |
| Repudiation | Abstreiten von Berechnungen oder Admin-Aktionen | `frontend`, `backend`, `db` | Serverseitige Eigentümerzuordnung; pseudonyme Log-Felder (`user_id`, Rolle, Request-ID) | Kein dediziertes Audit-Log dokumentiert (Datenmodell: `users`, `sessions`, `calculations`); Logs kann ändern, wer Container- oder Host-Zugriff hat |
| Information Disclosure | Lesen fremder Historie | `frontend`, `db` | Rollenabhängige Leseregeln, Eigentümer serverseitig, einheitliche `404` für fremd/verborgen, `timeout` auch für Admin verborgen | Admin liest per Design fremde `done`/`error`-Einträge; direkter DB-Zugriff umgeht die App-Regeln |
| Information Disclosure | Abgreifen von Session-, CSRF- oder Bearer-Tokens | Browser, Dienste | `HttpOnly`, `SameSite=Lax`, keine Tokens in JavaScript, Storage oder URLs; Dienst-Tokens kurzlebig (standardmäßig 60 s) | Ohne TLS kein `Secure`-Cookie; XSS im selben Origin kann im Namen der Session handeln und das CSRF-Cookie lesen (nicht die `HttpOnly`-Session-ID), ein kompromittierter Host-Prozess mit entsprechenden Rechten kann den Klartext-Verkehr mitlesen; Replay innerhalb der TTL |
| Information Disclosure | Offenlegung von Secrets, DB- oder Redis-Zugang | `db`, `mq`, alle Container | Keine Host-Ports, Redis-Passwort aus der Umgebung, `config/local-secrets.conf` git-ignoriert; `otel_monitor` (nur `pg_monitor`) ist ausschließlich für Telemetrie eingeschränkt | `env_file` reicht die gesamte lokale Konfiguration an mehrere Dienste; ein kompromittierter Dienst sieht mehr Secrets als nötig; `frontend` und `backend` verbinden sich als PostgreSQL-Init-Superuser (`POSTGRES_USER`), getrennte Least-Privilege-App-Rollen sind offene Härtungsmaßnahme; die Datei ist nur durch Host-Dateirechte geschützt |
| Information Disclosure | Telemetrie-Inhalte | Collector, `oteltui`, `otel-mcp` | `/healthz`-Filter, zentrale Redaction (`attributes/redact`, `transform/redact`), TLS und OIDC auf den Haupteingängen; Datenklassifikation in [Observability](observability.md#zentrale-redaction-und-datenklassifikation) | Die Redaction ist namensbasiert bzw. auf bekannte Schlüssel begrenzt und entfernt keine sensiblen Werte aus freiem Text, unauffällig benannten Attributen oder Resource-Attributen; keine dokumentierte Retention; `oteltui` nimmt OTLP ohne dokumentierte Authentifizierung an, `otlp/pg` und `otlp/nginx` sind unauthentifiziert; bei aktivem Debug-Exporter gehen Traces an den Host-Loopback-Dienst |
| Information Disclosure | Auslesen der Collector-Selbstmetriken und des Health-Endpoints | `otel-collector` (`8888`, `13133`) | Keine Host-Ports; Erreichbarkeit nur über `core_net` und `edge_net` | Beide Listener lauschen ohne Authentifizierung auf allen Interfaces des Collectors: `health_check` auf `13133` und der Prometheus-Reader der Eigenmetriken auf `8888`. Ein Angreifer im internen Netz liest Pipeline-, Receiver- und Exporter-Namen sowie Zähler; einen Schreibpfad gibt es nicht. Als Restrisiko akzeptiert |
| DoS | Flut auf Browser- oder Ingest-Pfade | `webui`, `frontend` | `limit_req` mit `30r/s` und `burst=60` je Zone; `256 KiB`; nur `POST`; Worker-Semaphore (16 gleichzeitig, 128 wartend) mit `503` | Das Limit gilt pro Client-Adresse: mehrere Nutzer hinter derselben Adresse teilen das Kontingent; ein einzelner lokaler Prozess kann es ausschöpfen |
| DoS | Ressourcenerschöpfung im `core_net` | Collector, `oteltui`, `db`, `mq` | `memory_limiter` (128 MiB), Batch-Prozessor, Healthchecks, `read_only` und Capability-Verzicht | Ein Akteur im `core_net` kann unauthentifiziert an die Container-Ports `4319` oder `4320` senden oder die OTLP-Senke fluten |
| Elevation | Ausweitung `user` → `admin` | `frontend` (Admin-Endpunkte) | Rolle je Request aus `users`, Admin-Check, CSRF, Selbst-Aussperrung mit `400`, Session-Invalidierung bei Rollen-, Status- oder Passwortänderung ([ADR-011](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md)) | Eine kompromittierte Admin-Session hat volle Kontrolle; das Rollenmodell kennt nur `admin` und `user` |
| Elevation | Verlassen des Containers oder Rechteausweitung darin | alle Dienste | Non-Root-UIDs, `read_only`, `cap_drop: ALL`, `no-new-privileges`, SELinux-Label (`:Z` an den Dienst-Mounts, `chcon` für `/certs`) | Kernel- und Runtime-Schwachstellen bleiben; wer Podman auf dem Host bedienen darf, ist ohnehin privilegiert |
| Elevation | Direktaufruf interner, ungeschützter Endpunkte | `4319`, `4320` (Collector-Container-Ports), `4317` (Frontend-Relay), `oteltui`, `stub_status` (`8081`) | Netzsegmentierung, keine Host-Ports; `stub_status` nur unter exakter Location, übrige Pfade `404` | Wer im `core_net` ausführt, erreicht sie ohne Token; der Collector hängt im `edge_net` (nur für das Scraping von `webui:8081/stub_status`), was seine Erreichbarkeit aus dem edge-Segment erhöht; das Frontend-Relay auf `4317` nimmt Klartext ohne Token an |
| Elevation | Fehlkonfiguration durch den Bediener | Compose, Loopback-Bindung, Debug-Toggle | Dokumentierte Defaults; Debug-Exporter standardmäßig aus | `LOOPBACK_BIND` und `WEBUI_PORT` sind konfigurierbar; eine Änderung weg von Loopback exponiert die WebUI. Der Debug-Toggle und manuelle Cert-Rechte vergrößern die Angriffsfläche im Betrieb |

### Bewusste und verworfene Risiken

- **TLS-Bereitstellung:** TASK-62 konfiguriert TLS in Nginx; Zertifikat,
  Schlüssel-Mount und Host-Portbindung sind noch in TASK-63 einzubinden. Ohne
  diese Stack-Integration ist der vorgesehene `https://localhost:8110`-Zugang
  nicht als laufender Restart-v2-Pfad belegt
  ([Auth](auth.md#umsetzungsstand)).
- **`4319` (`otlp/pg`) ohne Authentifizierung:** `pg_otel` kann keine
  kurzlebigen OIDC-Tokens erneuern; der Port ist ausschließlich für `pg_otel`
  im `core_net` gedacht und wird nie am Host veröffentlicht. Die Haupteingänge
  bleiben geschützt
  ([Observability](observability.md#otlp-authentifizierung)).
- **`4320` (`otlp/nginx`) ohne Authentifizierung und TLS:** Der OTel-Exporter
  der Nginx-Seite kann weder TLS noch kurzlebige OIDC-Tokens erneuern. Der
  gRPC-Eingang ist nur in der Traces-Pipeline eingebunden, nie am Host
  veröffentlicht und für die Nginx-Telemetrie im `edge_net` gedacht. Erreichbar
  ist er aus `core_net` und `edge_net`. Die Nginx-Seite sendet an das
  Klartext-Relay des Frontends auf `4317`, das ohne Token an `4320`
  weiterleitet; eingespeiste Traces sind nicht kryptografisch an den Sender
  gebunden ([Observability](observability.md),
  [ADR-012](adr/ADR-012-collector-edge-net-and-otlp-tls.md)).
- **Workload-Token-Abruf über Klartext-HTTP:** Die OTLP-Sender (`frontend`,
  `backend`, `calcops`) holen ihr Workload-Token per Client-Credentials von
  `http://frontend:8000/auth/workload-token` (`OTLP_TOKEN_URL`); Client-ID,
  Client-Secret und das ausgestellte Token reisen dabei unverschlüsselt durch
  das Container-Netz, während der Collector-Eingang selbst TLS verwendet. Das
  Restrisiko wird bewusst getragen: Die Tokens sind kurzlebig (60 s), das
  Frontend hat keinen Host-Port, und der Verkehr bleibt auf `core_net` und
  `edge_net` beschränkt. Wer dort Verkehr mitschneiden oder einen Container
  kompromittieren kann, liest Client-Secret und Tokens im Klartext; das
  Client-Secret selbst ist langlebig und nur durch die Host-Dateirechte
  geschützt. TLS am Token-Endpunkt oder eine kurzlebigere, rotierende
  Client-Anmeldung bleibt offen
  ([Auth](auth.md#restrisiken-und-offene-punkte)).
- **Collector im `edge_net` und `stub_status` auf `8081`:** Nur so sind die
  Nginx-Performance-Metriken scrapebar. `8081` ist nicht am Host veröffentlicht,
  und die Location ist exakt begrenzt; es entsteht keine neue Host-Fläche.
- **Loopback-Bindung als einzige Host-Fläche:** Ein Port auf Loopback ist die
  kleinste sinnvolle Exposition. Die Verantwortung für eine abweichende
  `LOOPBACK_BIND`-Konfiguration liegt beim Bediener.
- **Session-Store in PostgreSQL:** Ein Datenspeicher für Nutzer und Sessions
  erlaubt gezielte Invalidierung, und ein DB-Leak liefert nur Hashes; dafür
  entstehen Lookup-Kosten, `last_seen`-Schreiblast und Cleanup-Aufwand
  ([ADR-010](adr/ADR-010-session-store-postgresql.md)).
- **Zwei Rollen `admin`/`user`:** Für das Referenzprojekt ausreichend; Admin ist
  bewusst mächtig, feinere Rechte (etwa je Eintrag) wurden verworfen
  ([ADR-011](adr/ADR-011-eigene-users-tabelle-und-admin-verwaltung.md)).
- **Kein MFA, keine Selbstregistrierung, kein Passwort-Reset:** Bewusste
  Phase-1-Abgrenzung; die Passwortsicherheit hängt an Argon2id und der
  Geheimhaltung von `config/local-secrets.conf` ([auth.md](auth.md)).
- **Kein Replay-Schutz für Dienst-Tokens:** Eine `jti`-Denylist bräuchte
  zusätzlichen Zustand; die kurze TTL begrenzt das Fenster
  ([auth.md](auth.md#restrisiken-und-offene-punkte)).
- **Kein externer IdP in Phase 1:** [ADR-009](adr/ADR-009-lokale-session-auth-und-token-aussteller.md)
  hält den Prüfvertrag kompatibel zu einem späteren OIDC-Issuer; der
  Migrationspfad bleibt offen.
- **Debug-Exporter `otel-mcp`:** Standardmäßig aus und nur auf dem
  Host-Loopback; die Aktivierung ist ein temporärer Debugging-Zustand
  ([ADR-004](adr/ADR-004-otel-mcp-debug-exporter.md)).

## Meldung von Sicherheitsproblemen

Sicherheitsrelevante Befunde werden im Task-Kontext dokumentiert und vor dem
Merge behoben. Bei Unsicherheit wird der Task blockiert und der Orchestrator
informiert.
