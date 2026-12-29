# Projektübersicht: Verteilter Taschenrechner

## Zweck

Dieses Projekt ist ein praxisnahes Referenz- und Testprojekt für
`oh-my-opencode-slim`: Multi-Agent-Orchestrierung mit Spezifikation, isolierten
Git-Worktrees, Spec-Driven Development und TDD. Fachlich entsteht ein verteilter
Taschenrechner mit Multi-User-Anmeldung und per-User-Historie, dessen
Komponenten in getrennten Containern laufen.

## Ziele

1. **Selbstgeschlossenheit:** Alle Dateien, Caches, virtuellen Umgebungen und
   Worktrees liegen unter der Git-Wurzel. Es gibt keinen Zugriff auf System-Temp
   oder Verzeichnisse außerhalb des Projektbaums.
2. **Klare Komponentenarchitektur:** `webui`, `frontend`, `backend`, die vier
   Berechnungsdienste `calc-add`, `calc-sub`, `calc-mul`, `calc-div`, `db` und
   `mq` plus Observability (`otel-collector`, `oteltui`), jeweils im eigenen
   Container.
3. **Minimale Angriffsfläche:** Nur die WebUI exponiert einen Loopback-Port
   (`https://localhost:8110`, `WEBUI_PORT`, Standard `8110`, TLS). Interne
   Netze sind strikt getrennt.
4. **Zweigeteilte WebUI:** Eingabe und aktuelles Ergebnis oben, die Historie mit
   Zeitstempel unten. Die Historie ist rollenabhängig: `user` sieht die neuesten
   10 eigenen Einträge, `admin` die Union der neuesten 10 je Nutzer (max. 30)
   (siehe [`auth.md`](auth.md) und [`architecture.md`](architecture.md)).
5. **Asynchroner Berechnungsfluss:** REST außen, gRPC zwischen Frontend und
   Backend sowie interne HTTP/JSON-Weiterleitung an den passenden
   Berechnungsdienst; Persistenz vor Nachricht, Ergebnisabholung über Redis
   Streams.
6. **Durchgängige Telemetrie:** Ein korrelierter Trace vom Browser bis zur
   Datenbank, sichtbar in `otel-tui`.
7. **Produktionsnahe Governance:** Dokumentation, Hooks, Qualitätsschranken,
   Aufgabenverwaltung und reproduzierbare Umgebung.

## Meilenstein-Baseline

M2 wird als ausdrücklich autorisierte Baseline-Ausnahme unter dem Namen
„OpenAI Routing“ geführt (akzeptierte Entscheidung `decision-1`,
Backlog-Meilenstein `m-2`). M3–M9 bleiben gegenüber der vereinbarten Baseline
unverändert.

## Nicht-Ziele

- Externer Identity Provider, SSO, Self-Service-Registrierung,
  Passwort-Reset per E-Mail oder Mehr-Faktor-Authentifizierung (Phase 1,
  siehe [`auth.md`](auth.md)).
- Freitext-Formelparser mit Klammern oder Operator-Präzedenz.
- Externe CI-Runner für Deployment und Release, Cloud- oder
  Kubernetes-Deployment. Die GitHub-Security-Automatisierung (CodeQL,
  Dependabot, Dependency Review) ist davon nicht betroffen und in
  [`ADR-008`](adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md)
  geregelt.

Die Veröffentlichung als öffentliches GitHub-Repository ist reine
Veröffentlichung, kein Integrationspfad (siehe
[`ADR-007`](adr/ADR-007-oeffentliches-github-repository.md)).

## Erfolgskriterien

- `scripts/doctor.sh` endet mit Exit `0`.
- `shellcheck`, `taplo`, `yamllint`, `ruff`, `pyright`, `pytest` und `bats` laufen
  grün.
- `main` ist technisch gegen direkte Pushes geschützt.
- Die E2E-Suite prüft den einzigen exponierten Port, die horizontale
  Zweiteilung und eine fehlerfreie Telemetrie-Zustellung (`accepted_spans > 0`,
  `failed_spans == 0`).

## Technischer Rahmen

- Host: Linux (Fedora), SELinux enforcing, Rootless Podman, `podman-compose`.
- Python 3.12 im `.venv` und in allen Python-Containern.
- `uv` für Lockfile und Synchronisation.
- PostgreSQL 16, Redis Streams 7, Nginx unprivileged mit OTel-Modul,
  gemeinsame Python-3.12-Anwendung und Image für die vier calcops-Dienste,
  OpenTelemetry Collector Contrib, `otel-tui`.

Details: [`architecture.md`](architecture.md), [`security.md`](security.md) und die
freigegebene Spezifikation unter `docs/superpowers/specs/`.
