# Aufgabenverwaltung mit `backlog`

Aufgaben leben in `backlog/tasks/` und werden ausschließlich über die
`backlog`-CLI gepflegt. `AGENTS.md` verweist nur auf diese Dokumentation.
Für Aufrufe außerhalb der Git-Wurzel und aus der Orchestrator-Sitzung ist der
Wrapper `scripts/backlog.sh` Pflicht; er wechselt in den Haupt-Checkout
(Git-Wurzel).

## Grundbefehle

```bash
# Aufgabenliste anzeigen
scripts/backlog.sh task list --plain

# Aufgabe ansehen
scripts/backlog.sh task view TASK-1

# Neue Aufgabe anlegen
scripts/backlog.sh task create "Kurzer Titel" -d "Kontext, Ergebnis und Abnahmekriterien"

# Status ändern
scripts/backlog.sh task edit TASK-1 -s "In Progress"
scripts/backlog.sh task edit TASK-1 -s "Done"
```

Der Orchestrator darf den Backlog selbst lesen und pflegen: Aufgaben anlegen,
bearbeiten und ihren Status setzen – ausschließlich über `backlog` bzw.
`scripts/backlog.sh`. Direkte Dateibearbeitung unter `backlog/` ist gesperrt.

## Status

Maßgeblich ist `backlog/config.yml`: `statuses` führt `To Do`, `In Progress`
und `Done`, neue Aufgaben starten mit `default_status` `To Do`.

- **To Do:** spezifiziert und umsetzbar.
- **In Progress:** aktiv in Bearbeitung.
- **Done:** abgeschlossen, getestet, integriert.

## Konventionen

- Ein Task entspricht einer abgeschlossenen, testbaren Einheit aus dem
  Implementierungsplan.
- Der Task-Text nennt Ziel, Kontext und relevante Abnahmekriterien.
- Vor dem Abschluss werden die zugehörigen Tests und Qualitätsschranken
  ausgeführt.
- Task-IDs werden in Commit-Nachrichten und Berichten referenziert
  (`TASK-<nr>`).

## Backlog- und Branch-IDs

Für Aufgabenverweise sind die Backlog-IDs maßgeblich. Bei den inhaltlich
zugeordneten Branches ab `TASK-14` liegt die Branch-Nummer jeweils um eins über
der Backlog-ID. Branch `TASK-13` und Branch `TASK-18` hatten keine passenden
Backlog-Aufgaben; sie wurden als TASK-18 beziehungsweise TASK-19 nachgetragen.

| Branch | Backlog |
|---|---|
| TASK-13 | TASK-18 |
| TASK-14 | TASK-13 |
| TASK-15 | TASK-14 |
| TASK-16 | TASK-15 |
| TASK-17 | TASK-16 |
| TASK-18 | TASK-19 |

## Initialisierte Aufgaben

Das Projekt wurde mit sechs Aufgaben initialisiert. Die Aufgabentitel sind
historisch: Die ursprüngliche SOAP-Schnittstelle zwischen `frontend` und
`backend` wurde später durch gRPC ersetzt
([ADR-013](adr/ADR-013-grpc-statt-soap.md)).

| ID | Thema |
|---|---|
| TASK-1 | Projekt-Fundament, Governance, Hooks, Python-3.12-Umgebung |
| TASK-2 | Gemeinsamer Domänen-Kern (Decimal, SOAP, OTel) |
| TASK-3 | Backend-Service (SOAP/WSDL, Worker, PostgreSQL-Init) |
| TASK-4 | Frontend-Service (REST, SOAP-Client, Redis, OTel-Gateway) |
| TASK-5 | WebUI (zweigeteilte Oberfläche, Browser-Tracing, Nginx) |
| TASK-6 | Integrations-Suite, podman-compose-Stack, Playwright-E2E |

## Konfiguration

Die Backlog-Konfiguration liegt unter `backlog/config.yml`. Sie ist versioniert,
damit alle Beteiligten denselben Aufgaben-Workflow nutzen.

## 8. Backlog im Haupt-Checkout

Backlog-Änderungen laufen nicht über einen Feature-Worktree, sondern
ausschließlich im Haupt-Checkout (Git-Wurzel) auf dem täglichen Branch
`backlog/<JJJJ-MM-TT>` mit dem Trailer `Role: backlog`. Tagsüber werden Tasks
über `scripts/backlog.sh` gepflegt; der Wrapper löst den Haupt-Checkout über
`git rev-parse --path-format=absolute --git-common-dir` auf und reicht alle
Argumente an `backlog` durch. Der `pre-commit`-Hook
`.githooks/hooks/pre-commit/080-backlog-worktree` lehnt Commits ab, die in
einem verknüpften Worktree Pfade unter `backlog/` stagen. Der
`backlog/<datum>`-Branch enthält ausschließlich Pfade unter `backlog/` und
wird per `git merge --no-ff` oder Pull Request nach `main` integriert.
