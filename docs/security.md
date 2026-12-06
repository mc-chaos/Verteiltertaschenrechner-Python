# Sicherheit

## Leitlinien

1. **Minimale Exposition:** Einziger zum Host exponierter Port ist die WebUI auf
   Loopback (`http://localhost:8080`). `frontend`, `backend`, `db`, `mq`,
   `otel-collector` und `oteltui` sind nur intern erreichbar.
2. **Netzsegmentierung:** `edge_net` enthält ausschließlich `webui` und
   `frontend`. `core_net` enthält `frontend`, `backend`, `db`, `mq`,
   `otel-collector` und `oteltui`.
3. **Secrets:** Keine Secrets und keine rohen IP-Adressen im Repository.
   Versioniert wird nur `config/env-template` mit Platzhaltern. Lokale Werte
   stehen in der git-ignorierten Datei `config/local-secrets.conf`.
4. **XML-Härtung:** SOAP-Envelopes werden ausschließlich mit
   `defusedxml.ElementTree` geparst. `DOCTYPE`- und `ENTITY`-Payloads werden
   kontrolliert als `SoapEnvelopeError` abgewiesen (kein XXE, keine
   Entity-Expansion).
5. **Keine lokalen LLM-Ordner im Git:** `.claude/`, `.opencode/` und `.cursor/`
   sind von Beginn an ignoriert.

## Container-Härtung

Alle Anwendungscontainer laufen nach dem Prinzip der geringsten Rechte:

- `read_only: true` mit `tmpfs` für temporäre Dateien,
- `cap_drop: [ALL]`,
- `no-new-privileges`,
- dedizierte Non-Root-User (z. B. `uid 10001`),
- gepinnte Image-Tags, keine `:latest`-Tags,
- SELinux-` :Z`-Label auf exklusiven Bind-Mounts,
- Healthchecks für `db`, `mq`, `frontend` und `backend`; die distroless
  Container `otel-collector`/`oteltui` sowie `webui` werden über
  Readiness-/HTTP-Gates (Collector-Health-Endpunkt, Nginx-`/healthz`,
  `depends_on`-Bedingungen) geprüft.

`webui` nutzt ein unprivilegiertes Nginx-Image (`1.27.5-alpine-otel`) mit
`server_tokens off`.

## Gehärteter OTLP-Pfad

`POST /otel/v1/traces` ist auf exakte Methode (`POST`) beschränkt, akzeptiert
maximal 256 KiB und ist rate-limitiert. Nicht-`POST`-Aufrufe und zu große
Payloads werden am Gateway abgewiesen, bevor sie den Collector erreichen.

## Secret-Scan

Der `pre-commit`-Hook prüft gestagte Dateien auf typische Secret-Muster
(Private Keys, Cloud-Zugangsschlüssel, Token-Präfixe). Ein Treffer bricht den
Commit ab.

## Meldung von Sicherheitsproblemen

Sicherheitsrelevante Befunde werden im Task-Kontext dokumentiert und vor dem
Merge behoben. Bei Unsicherheit wird der Task blockiert und der Orchestrator
informiert.
