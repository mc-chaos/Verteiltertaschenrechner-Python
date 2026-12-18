# Sicherheit

## Leitlinien

1. **Minimale Exposition:** Einziger zum Host exponierter Port ist die WebUI auf
   Loopback (`http://localhost:8080`). `frontend`, `backend`, `calc-add`,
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
4. **XML-Härtung:** SOAP-Envelopes werden ausschließlich mit
   `defusedxml.ElementTree` geparst. `DOCTYPE`- und `ENTITY`-Payloads werden
   kontrolliert als `SoapEnvelopeError` abgewiesen (kein XXE, keine
   Entity-Expansion).
5. **Keine lokalen LLM-Ordner im Git:** `.claude/`, `.opencode/` und `.cursor/`
   sind von Beginn an ignoriert.

Der `stub_status` ist ausschließlich im internen Netz erreichbar: `webui`
liefert ihn auf dem zweiten Listener `8081` unter `location = /stub_status`;
alle anderen Pfade auf diesem Port antworten mit `404`, und Port `8081` wird
nicht am Host veröffentlicht. Die Mitgliedschaft des `otel-collector` im
`edge_net` ist rein für dieses Scraping nötig (`nginx`-Receiver,
`webui:8081/stub_status`, 30 s). Daraus entsteht keine neue Host-Angriffsfläche;
der Collector veröffentlicht weiterhin keinen Port.

## Container-Härtung

Die Härtung ist dienstspezifisch konfiguriert:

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
- Es werden keine `:latest`-Tags verwendet; für Bind-Mounts ist das
  SELinux-Label `:Z` gesetzt.
- `db`, `mq`, `frontend` und `backend` haben Compose-Healthchecks. `webui`
  stellt außerdem `/healthz` bereit.

`webui` nutzt ein unprivilegiertes Nginx-Image (`1.27.5-alpine-otel`) mit
`server_tokens off`.

Die eigenen `frontend`-, `backend`- und calcops-Images laufen mit UID `10001`;
`webui` läuft mit UID `101`. Der `otel-collector` wird in `podman-compose.yml`
explizit mit `user: "10001:10001"` gestartet.

## API-Rate-Limit

Das Nginx-Gateway begrenzt Anfragen an `/api/` pro Client-Adresse auf
`30r/s`; ein Burst von 60 Anfragen wird ohne Verzögerung weitergeleitet
(`burst=60 nodelay`). Überschreitungen erhalten HTTP `429`. Dieses Limit
verwendet eine eigene Zone und gilt zusätzlich zum separaten Limit für
`/otel/v1/traces`.

## Gehärteter OTLP-Pfad

`POST /otel/v1/traces` ist auf exakte Methode (`POST`) beschränkt, akzeptiert
maximal 256 KiB und ist mit `30r/s` sowie `burst=60 nodelay` rate-limitiert.
Das Rate-Limit verwendet eine eigene Zone. Nicht-`POST`-Aufrufe und zu große
Payloads werden am Gateway abgewiesen, bevor sie den Collector erreichen.
Für diesen Ingest-Pfad sind Nginx-Tracing und die Verarbeitung des Trace-Kontexts
abgeschaltet. Alle anderen Pfade unter `/otel/` antworten unmittelbar mit HTTP
`404` und fallen weder auf `location /` zurück noch erzeugen sie Nginx-Spans.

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

## Meldung von Sicherheitsproblemen

Sicherheitsrelevante Befunde werden im Task-Kontext dokumentiert und vor dem
Merge behoben. Bei Unsicherheit wird der Task blockiert und der Orchestrator
informiert.
