# ADR-004: Schaltbarer Debug-Exporter fuer `otel-mcp`

- **Datum:** 2026-12-06
- **Status:** Akzeptiert

## Kontext

Die bestehende Traces-Pipeline exportiert ausschliesslich an `otel-tui`. Fuer
das Debugging mit einem KI-Agenten steht auf dem Host zusaetzlich `otel-mcp`
unter `http://localhost:4319` bereit. Es soll Traces aus dem Container-Stack
empfangen, ohne den Collector dauerhaft umzukonfigurieren oder Container neu zu
starten.

## Entscheidung

Der Collector definiert einen zusaetzlichen, standardmaessig inaktiven
OTLP/HTTP-JSON-Exporter `otlphttp/otel_mcp` mit dem Endpoint
`http://host.containers.internal:4319`. Er bleibt unter `exporters:` definiert,
ist aber erst dann wirksam, wenn die markierte Zeile
`- otlphttp/otel_mcp  #Debugging otel-traces` in
`service.pipelines.traces.exporters` aktiv ist.

Die Aktivierung erfolgt ueber genau eine Zeile:

- manuell: Toggle-Zeile entkommentieren und `scripts/reload-otel-collector.sh`
  ausfuehren,
- programmatisch: `scripts/toggle-otel-debug.sh on|off|status` aendert nur diese
  markierte Zeile, prueft `yamllint` und laedt die Konfiguration bei laufendem
  `otel-collector` automatisch per `SIGHUP` live neu.

Der committete Standardzustand ist `off`; `on` ist ein temporaerer
Debugging-Zustand.

## Konsequenzen

- **Positiv:** Debugging-Traces fliessen ohne Container-Neustart und ohne
  dauerhafte Aenderung der Produktions-Pipeline direkt in `otel-mcp`.
- **Positiv:** Ein einziger, klar markierter Toggle und ein validierender
  Reload halten die Konfiguration konsistent; `yamllint` schuetzt vor
  kaputten Aenderungen.
- **Negativ:** Bei aktivem Exporter entsteht zusaetzlicher ausgehender
  OTLP/HTTP-Traffic zum Host.
- **Sicherheit:** `otel-mcp` lauscht nur auf dem Host-Loopback; der Container
  erreicht es ueber `host.containers.internal`. Es wird kein neuer Host-Port
  exponiert.
