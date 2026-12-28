# AGENTS.md — Verbindliche Projektregeln

Diese Datei ist der kompakte Einstiegspunkt für alle Agenten und Menschen, die an
diesem Repository arbeiten. Die vollständigen, thematisch getrennten Regeln liegen
unter [`docs/index.md`](docs/index.md).

## Einstieg (Anker-Kette)

1. [`README.md`](README.md) — Zweck, Setup, Nutzung.
2. [`docs/index.md`](docs/index.md) — Dokumentations-Index.
3. [`docs/PROJECT.md`](docs/PROJECT.md) — Projektübersicht und Ziele.
4. Themen-Shards: [`docs/principles.md`](docs/principles.md),
   [`docs/workflow.md`](docs/workflow.md), [`docs/quality.md`](docs/quality.md),
   [`docs/security.md`](docs/security.md),
   [`docs/task-management.md`](docs/task-management.md),
   [`docs/architecture.md`](docs/architecture.md),
   [`docs/observability.md`](docs/observability.md).
5. Freigegebene Spezifikation:
   [`docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md`](docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md).

## Nicht verhandelbare Regeln

- **Selbstgeschlossenheit:** Alle Dateien, Caches und temporären Daten bleiben unter
  der Git-Wurzel (`tmp/`, `.venv/`, `worktrees/`). Kein Zugriff auf System-Temp.
- **Lokale Integration, öffentliche Veröffentlichung:** `main` ist geschützt.
  Feature-Arbeit erfolgt in `worktrees/<slug>/` auf
  `feature/TASK-<nr>-<slug>` und wird nach grünen Checks lokal mit
  `git merge --no-ff` oder über einen Pull Request integriert. Push ist Teil
  des normalen Workflows. Direkte Pushes auf `main` sind verboten
  (GitHub-Branch-Protection und
  `.githooks/hooks/pre-push/010-prevent-main-push`); Änderungen gehen über
  einen Branch (`feature/TASK-<nr>-<slug>` oder `release/<name>`) und einen
  Pull Request. Direkte Commits auf lokalen `main` blockiert
  `.githooks/hooks/pre-commit/090-main-commit-guard`; Merge-Commits aus
  `git merge` bleiben erlaubt. Das Projekt wird als öffentliches
  GitHub-Repository `https://github.com/mc-chaos/Verteiltertaschenrechner-Python`
  veröffentlicht (siehe [`docs/workflow.md`](docs/workflow.md)).
- **Synchronisation vor Meilensteinen:** Der lokale `main` wird regelmäßig mit
  `origin/main` synchronisiert – spätestens zum Abschluss eines Epics oder
  Meilensteins. Pflicht-Prüfpunkt vor dem Start eines neuen Meilensteins:
  `git fetch origin` und `git rev-list --left-right --count origin/main...main`
  müssen `0\t0` liefern. Andernfalls zuerst ausstehende Commits über Branch und
  Pull Request nach `origin/main` bringen und lokal mit
  `git pull --ff-only origin main` nachziehen, bevor neue Arbeit beginnt.
- **Merge-Trailer:** Merge-Commits werden immer mit
  `-m "Role: <rolle>" -m "Task: <id>"` abgeschlossen. Bricht der Hook den
  Merge-Commit ab, wird der Merge mit `git commit` samt Trailern nachgezogen
  statt erneut zu mergen.
- **TDD:** Erst ein fehlschlagender Test (RED), dann die minimale Implementierung
  (GREEN), dann Refactoring. Keine Funktionalität ohne Test.
- **Pflicht-Header:** Jedes Shell- und Python-Skript beginnt mit
  `# Linting: ...`, `# Testing: ...`, `# Frameworks: ...`.
- **Sicherheit:** Keine Secrets oder rohen IP-Adressen im Repository. Versioniert
  wird nur `config/env-template`; lokale Werte stehen in der ignorierten Datei
  `config/local-secrets.conf`. Der interne Vertrag ist gRPC/protobuf (ADR-013);
  SOAP/XML wird nicht mehr verarbeitet – falls fremdes XML hinzukommt,
  ausschließlich mit `defusedxml` parsen.
- **Sprache:** Dokumentation und Fehlermeldungen auf Deutsch, Code-Bezeichner und
  Commit-Typen auf Englisch (Conventional Commits).
- **Bus-Kommunikation:** Der Agent-Bus ist die gemeinsame Ablage für Nachrichten
  zwischen den Orchestrator-Sitzungen (Workroot und Projekte) und für den
  Austausch von Dokumenten. Er ist asynchron: Eine Nachricht wartet, bis die
  Ziel-Sitzung sie liest. Er verbindet Projekte und Workroot, ohne dass eine
  Sitzung in einer anderen gestartet werden muss oder ein Mensch weiterreicht.
  Eine Nachricht mit dem Betreff „Ping“ wird immer mit dem Betreff „Pong“
  beantwortet, samt kurzer Bestätigung, dass der Bus erreichbar ist. Ein „Pong“
  wird nicht beantwortet: Der Round-Trip endet mit dem Pong.
- **Kontext-Kompaktierung:** Wird der Kontext zu groß, kann die
  Orchestrator-Sitzung ein `/compact` per Bus bestellen: `bus_send` an
  `opencode-slim-test` mit `kind: task`, `subject: "Bestellung: /compact"`,
  `state: submitted`, `refs: {"project": "<eigene Projekt-ID>"}` und einem kurzen
  Grund im Text. Der Bus-Watcher im Workroot erkennt dieses Muster und löst die
  Kompression aus; ein eigenes Werkzeug gibt es nicht. Die Antwort ist ein Event
  (`completed` heißt gesendet, nicht ausgeführt).
- **Council:** Abstimmungen des Council (Rundruf über den Agent-Bus an alle
  Projekte) führe ich vollständig autonom durch: Voten einsammeln, nach Mehrheit
  entscheiden, Ergebnis dokumentieren. Dafür brauche ich keine Rückfrage beim
  Menschen; das Ergebnis bleibt im Backlog nachvollziehbar.
- **Qualitätsschranken:** `shellcheck`, `taplo`, `yamllint`, `ruff`, `pyright`,
  `pytest`, `bats` müssen vor dem Merge grün sein.

## Schnellbefehle

```bash
# Umgebung prüfen
scripts/doctor.sh

# Sync-Stand prüfen (vor neuem Meilenstein: 0 0 erwartet)
git fetch origin && git rev-list --left-right --count origin/main...main

# Hooks installieren (einmalig pro Repository)
bash .githooks/autohook.sh install

# Python-Umgebung synchronisieren (Python 3.12)
uv sync

# Tests und Linter
.venv/bin/pytest tests/unit -v
shellcheck scripts/*.sh .githooks/autohook.sh .githooks/hooks/*/*
taplo check pyproject.toml uv.toml
bats tests/unit/test_doctor_and_hooks.bats
```

## Aufgabenverwaltung

Aufgaben werden über die `backlog`-CLI in `backlog/tasks/` geführt, nicht in dieser
Datei. Details: [`docs/task-management.md`](docs/task-management.md).

Der Orchestrator darf `backlog …`, `scripts/backlog.sh …` und `git log`
selbst ausführen und den Backlog ausschließlich über die CLI bzw.
`scripts/backlog.sh` pflegen (der Rollen-Hook erlaubt dafür Commits unter
`backlog/`). Dateien schreibt er sonst nur `AGENTS.md` und den Agent-Bus
(`.bus/`); ein direkter `edit`/`write`-Zugriff auf `backlog/` besteht nicht.
