# ADR-012: Collector in `edge_net`, OTLP mit TLS und OIDC

- Datum: 2026-12-18
- Status: Akzeptiert

## Kontext

[ADR-003](ADR-003-single-port-otel-gateway.md) legt fest, dass `edge_net`
ausschließlich `webui` und `frontend` enthält und der Collector vollständig im
`core_net` bleibt. [ADR-005](ADR-005-pg-otel-and-full-otlp-signals.md)
wiederholt diese Einordnung für die PostgreSQL-Telemetrie.

In der Umsetzung sind zwei Punkte hinzugekommen, die diese Aussage präzisieren:

- Der Nginx im `webui` stellt Nginx-Metriken auf einem internen Port `8081`
  (`/stub_status`) bereit. Dieser Port ist nicht am Host veröffentlicht. Der
  Collector muss `webui:8081` erreichen können und ist deshalb zusätzlich im
  `edge_net` (`podman-compose.yml`).
- Die OTLP-Eingänge `4317` (gRPC) und `4318` (HTTP) sind TLS-terminiert und
  OIDC-geschützt. `pg_otel` kann keine kurzlebigen OIDC-Tokens erneuern; für die
  DB-Telemetrie gibt es deshalb den bewusst unauthentifizierten HTTP-Eingang
  `otlp/pg` auf `4319`. Der Receiver lauscht auf allen Interfaces des
  Collectors. Weil der Collector auch im `edge_net` hängt, ist `4319` nicht
  wirksam auf das `core_net` beschränkt, sondern technisch auch aus dem
  `edge_net` erreichbar.
- Der OTel-Exporter der Nginx-Seite kann ebenfalls weder TLS noch kurzlebige
  OIDC-Tokens erneuern. Nginx sendet deshalb gRPC an `frontend:4317`; das
  Frontend betreibt dort ein transparentes TCP-Relay ohne TLS und Token, das
  an den Collector-Receiver `otlp/nginx` auf `4320` weiterleitet. Der Receiver
  ist nur in der Traces-Pipeline eingebunden, lauscht auf allen Interfaces des
  Collectors und ist nie am Host veröffentlicht.

## Entscheidung

- Der `otel-collector` liegt in `core_net` **und** `edge_net`. Die Mitgliedschaft
  im `edge_net` dient ausschließlich dem Scrape von `webui:8081/stub_status`
  (Nginx-Receiver); es wird dadurch kein neuer Host-Port veröffentlicht.
- Die OTLP-Eingänge `4317`/`4318` werden per TLS terminiert (Zertifikat unter
  `/certs`) und über den `oidc`-Authenticator (Audience `otlp-collector`,
  RS256-Token des Frontends) geschützt.
- Der Eingang `otlp/pg` auf `4319` bleibt unauthentifiziert und ist die
  bewusste Ausnahme für `pg_otel`. Er wird nie am Host veröffentlicht.
  Erreichbar ist er aus `core_net` und – wegen der `edge_net`-Mitgliedschaft des
  Collectors – technisch auch aus `edge_net`; das verbleibende Restrisiko ist im
  [Threat Model](../security.md) benannt.
- Der gRPC-Eingang `otlp/nginx` auf `4320` bleibt unauthentifiziert und ohne
  TLS; er ist die bewusste Ausnahme für die Nginx-Telemetrie und nur in der
  Traces-Pipeline eingebunden. Das Frontend-Relay auf `4317` ist ein
  transparenter Klartext-Weiterleiter für Nginx im `edge_net` (Listen-Port
  `4317`, Ziel-Default `4320`). Auch `4320` wird nie am Host veröffentlicht.

## Konsequenzen

- **Positiv:** Nginx-Metriken sind ohne zusätzlichen exponierten Port erfassbar;
  der einzige Host-Port bleibt bei `webui`.
- **Positiv:** Anwendungs- und Infrastruktur-Telemetrie sind authentifiziert und
  verschlüsselt (der Workload-Token-Abruf beim Frontend selbst nicht, siehe
  Sicherheit); die DB-Telemetrie funktioniert ohne Token-Refresh. Nginx-Spans
  erreichen den Collector ebenfalls ohne Token-Erneuerung im Nginx-Exporter.
- **Negativ:** Die Aussage aus ADR-003 („`edge_net` enthält ausschließlich
  `webui` und `frontend`") gilt nicht mehr wörtlich und muss an dieser Stelle
  mitgelesen werden.
- **Sicherheit:** `4319` und `4320` sind unauthentifiziert. Der Schutz hängt an
  der internen Netztrennung und daran, dass die Ports nie am Host veröffentlicht
  werden – nicht an einer Beschränkung auf das `core_net`: Da der Collector auch
  im `edge_net` hängt, sind beide technisch auch aus `edge_net` erreichbar.
  Zusätzlich nimmt das Frontend-Relay auf `4317` Klartext ohne Token an.
  Auch der Workload-Token-Abruf der Sender
  (`POST http://frontend:8000/auth/workload-token`, Client-Credentials) läuft
  ohne TLS über das interne Netz; Client-Secret und Token sind dort im
  Klartext sichtbar. Getragen wird das, weil die Tokens kurzlebig (60 s) sind
  und das Frontend keinen Host-Port veröffentlicht. Das Restrisiko ist im
  [Threat Model](../security.md) benannt.
- **Auflage:** Die Erreichbarkeit von `4319` und `4320` aus dem `edge_net` sowie
  der Klartext-Relay-Listener auf `4317` werden neu bewertet, sobald weitere
  Container ins `edge_net` kommen oder einer der Eingänge abgesichert werden
  soll.

## Alternativen

- **Nginx-Metriken über das `frontend`-Gateway zuschneiden:** zusätzlicher
  Proxy-Pfad und -Verantwortung im `frontend`; verworfen, weil ein reiner
  Lese-Zugriff auf `8081` über das gemeinsame `edge_net` genügt.
- **`pg_otel` mit OIDC-Token betreiben:** erfordert Token-Refresh, den
  `pg_otel` nicht leistet; verworfen.
- **`4319` ebenfalls TLS/OIDC-geschützt:** für `pg_otel` nicht nutzbar;
  verworfen, dafür Netzgrenze als Schutz.
- **Nginx-Telemetrie über TLS/OIDC senden:** erfordert TLS- und
  Token-Erneuerung im Nginx-OTel-Exporter; verworfen, dafür ein
  unauthentifizierter, auf Traces begrenzter Eingang hinter dem
  Klartext-Relay.

## Verweise

- [ADR-003](ADR-003-single-port-otel-gateway.md),
  [ADR-005](ADR-005-pg-otel-and-full-otlp-signals.md)
- Umsetzung: `podman-compose.yml` (`otel-collector`, `webui`),
  `services/otel/otel-collector-config.yaml`,
  `services/webui/nginx.conf`, `services/frontend/config.py`,
  `services/shared/otel.py`
