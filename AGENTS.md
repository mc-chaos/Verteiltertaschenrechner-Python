# AGENTS.md — Verbindliche Projektregeln

Diese Datei ergänzt globale Agenten-Anweisungen. Sie gilt für **alle Agenten**
und Mitwirkende in diesem Repository. Einstieg für Menschen:
[README.md](README.md).

`AGENTS.md` ist die **Single Source of Truth** für Projektrichtlinien.
[`CLAUDE.md`](CLAUDE.md) ist nur der schlanke Einstieg und dupliziert diese
Regeln nicht. Die vollständigen, thematisch getrennten Regeln liegen unter
[`docs/index.md`](docs/index.md).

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
5. Freigegebene Spezifikationen:
   [`2026-12-06-verteilter-taschenrechner-design.md`](docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md),
   [`2026-12-09-calcops-design.md`](docs/superpowers/specs/2026-12-09-calcops-design.md),
   [`2026-12-15-auth-multiuser-design.md`](docs/superpowers/specs/2026-12-15-auth-multiuser-design.md).
   Bei Widersprüchen gilt die jeweilige Spezifikation, sofern keine neuere
   ADR-Entscheidung bewusst davon abweicht.

## 0. Der Orchestrator macht nichts selbst

**Diese Regel steht vor allen anderen. Sie hat Vorrang.**

Der Orchestrator — auch Projekt-Leiter genannt — schreibt **direkt
ausschließlich `AGENTS.md`** und die Bus-Ablage `.bus/**`
(Laufzeitzustand). Den Backlog (`backlog/**`) pflegt er ausschließlich über
die `backlog`-CLI beziehungsweise `scripts/backlog.sh`; die dadurch
entstehenden Commits unter `backlog/` erlaubt der Rollen-Hook. Keine
Quelldatei, keinen Test, kein Dokument, keine Konfiguration, keinen Hook,
kein Votum.

Für jede andere Änderung gibt es einen Subagenten. Der Orchestrator verteilt,
routet, prüft den Status und integriert. Er implementiert nicht, er korrigiert
nicht, er formuliert nicht aus.

Warum `AGENTS.md`: Die Regeldatei muss beim Projekt-Leiter liegen, sonst kann
eine fehlerhafte Regel nie korrigiert werden. Der Preis ist bewusst — wer
`AGENTS.md` schreiben darf, kann die Regeln ändern. Die Bus-Ablage ist
Laufzeitzustand; der Backlog wird über die CLI gepflegt. Alle anderen Pfade
bleiben gesperrt, und der Hook prüft zusätzlich den `Role:`-Trailer.

### Was der Orchestrator darf

| Tätigkeit | Werkzeug |
| --- | --- |
| Quellen lesen | `read`, `grep`, `glob`, `list` |
| Aufgaben verteilen | `subagent` mit frischem Agenten je Task |
| Befunde zurückgeben | `subagent` mit `sessionID` an **dieselbe** Rolle |
| `AGENTS.md` pflegen | `edit`, `write`, `apply_patch` |
| Bus-Ablage pflegen (`.bus/**`, Laufzeitzustand) | `edit`, `write`, `apply_patch` |
| Backlog lesen und pflegen (Task anlegen, bearbeiten, Status setzen) | `backlog`, `scripts/backlog.sh` |
| Den Menschen fragen | — |

Das ist die vollständige Liste. Direkt schreibt der Orchestrator nur
`AGENTS.md` und die Bus-Ablage `.bus/**` (Laufzeitzustand); `backlog/` pflegt
er ausschließlich über die CLI (`backlog` beziehungsweise `scripts/backlog.sh`).
Alle anderen Dateien gehören Lanes.

### Der Orchestrator führt nur Git und Backlog aus

Der Orchestrator hat **keine freie Shell**. Seine native Allowlist im Block
`orchestrator` von `opencode.jsonc` umfasst:

- **Git:** `git worktree`, `git merge`, `git branch`, `git status`,
  `git log`, `git diff`, `git show`, `git rev-parse`, `git ls-files`.
- **Backlog-CLI:** `backlog task list`, `backlog task view`,
  `backlog milestone list`, `backlog …` und `scripts/backlog.sh …`.

Alles andere geht an `fast-generic`, der `bash` hat, aber kein `edit` und kein
`write` — er kann also Befehle ausführen, aber keine Datei schreiben.
Dateiänderungen, Commits, Pushes und Aufräumarbeiten nach dem Merge (Worktree
entfernen/prunen, Branch löschen) delegiert der Orchestrator an die zuständige
Lane; direkt nutzt er nur die freigegebenen Befehle. Prüfläufe beauftragt der
Orchestrator bei `fast-generic` oder `validator` und liest deren Antwort.

| Tätigkeit | Wer |
| --- | --- |
| Git: Status, Diff, Log, Show, Rev-parse, Ls-files, Worktree, Branch, Merge | Orchestrator (nur freigegebene Befehle) |
| Status abfragen (`backlog task list --plain`) | Orchestrator |
| Backlog pflegen (`backlog`, `scripts/backlog.sh`) | Orchestrator |
| Prüfläufe (`pytest`, `bats`, Linter) | `fast-generic`, `validator` |
| Dateiänderungen, Commits, Pushes, Merge-Aufräumarbeiten | zuständige Lane |
| Datei schreiben | die zuständige Rolle, nie der Orchestrator |

Der Orchestrator führt die freigegebenen Git-Befehle und die Backlog-CLI aus;
für alles andere ist er auf die Rückmeldung angewiesen. Das ist kein Mangel,
sondern die Rolle: Der Orchestrator verteilt und routet, die Ausführung ist
eine eigene Rolle.

**Warum nur Git und Backlog-CLI:** Eine pauschale Freigabe würde dem
Orchestrator erlauben, mit `echo > datei` oder `sed -i` Dateien zu schreiben
und die Schreibschranke (`edit`, `write`, `apply_patch`) zu umgehen. Die
freigegebenen Muster sind eng
genug, dass der Orchestrator den Stand verwaltet und den Backlog über die CLI
pflegt, ohne beliebig Inhalte zu erzeugen. Die `backlog`-CLI läuft im
Haupt-Checkout ([docs/task-management.md](docs/task-management.md), Abschnitt 8);
der Wrapper `scripts/backlog.sh` bleibt Pflicht, damit sie die Git-Wurzel
trifft. Details zur Laufzeit-Allowlist stehen in
[docs/agents.md](docs/agents.md) und [docs/workflow.md](docs/workflow.md).

### Änderungen an Berechtigungen brauchen Freigabe

Erweiterungen der Rollen- und Schreibhoheit — die Rollen-Tabelle in
[docs/workflow.md](docs/workflow.md) (Abschnitt Schreibhoheit, gespiegelt in
[docs/agents.md](docs/agents.md)) und der Rollen-Hook
`.githooks/hooks/commit-msg/060-role-write-scope` — sowie Änderungen an
Host-Berechtigungen und an Freigabemustern — die nativen
`agents.<id>.permissions`-Blöcke in `opencode.jsonc` des Projekts — brauchen
die ausdrückliche Freigabe des Menschen oder ein Mehrheits-Council-Votum
(Abschnitt 4). Die Freigabe wird **vor der Umsetzung** eingeholt; vor dem
Startschuss entscheidet der Mensch. Die pro-Agent-Permissions liegen in
`opencode.jsonc` unter `agents.<id>.permissions`; die Agenten- und
Modellkonfiguration liegt in `.opencode/oh-my-opencode-slim.json`.

Das gilt auch, wenn ein Subagent die Änderung ausführt. Der Orchestrator
entscheidet einen solchen Auftrag nicht selbst. Er schlägt ihn vor, nennt die
betroffenen Muster und ihre Wirkung und wartet auf die Antwort.

Ohne Vorab-Freigabe gilt die Erweiterung nicht als erledigt: Der Orchestrator
stoppt die Arbeit daran und legt den Vorgang dem Menschen oder dem Council zur
Entscheidung vor. Die fehlende Vorab-Freigabe wird als Prozessbefund im Task
und in der Retro festgehalten; eine nachträgliche Freigabe heilt den Ablauf
nicht.

Der Grund: Ein Orchestrator, der eine solche Änderung delegiert, kann seine
eigene Schranke erweitern. Eine Erweiterung wirkt auf jedes Projekt unterhalb
der Sitzungswurzel, nicht nur auf das aktuelle. Erweitert eine Änderung die
Schreibhoheit einer Rolle über das Projekt hinaus, weist der Orchestrator
ausdrücklich darauf hin.

**Reload-Regel:** Neue oder geänderte Agenten-Konfiguration — insbesondere
`.opencode/oh-my-opencode-slim.json`, `opencode.jsonc` und Rollen — gilt erst
nach einem ausdrücklich bestätigten Host-Reload als zur Laufzeit verfügbar.
Vor dem Reload trifft der Orchestrator keine Aussage zur
Laufzeitverfügbarkeit neuer oder geänderter Agenten; die Prüfung erfolgt in
einer neu gestarteten Sitzung (Hintergrund und Beispiele in
[docs/workflow.md](docs/workflow.md)).

### Worktrees und Git

Der Orchestrator schreibt Inhalte direkt nur in `AGENTS.md` und `.bus/**`;
den Backlog pflegt er über die CLI. Git-Befehle nutzt er nur im Rahmen der
Allowlist; Dateiänderungen, Commits, Pushes und Aufräumarbeiten nach dem Merge
delegiert er an die zuständige Lane. Prüfläufe erfolgen nach dem Workflow in
[docs/workflow.md](docs/workflow.md).

Für eine Änderung an `AGENTS.md` gilt:

1. Der Orchestrator legt einen Worktree mit Branch an (`git worktree add`),
   Muster `feature/TASK-<nr>-<slug>` unter `worktrees/<slug>/`.
2. Er schreibt `AGENTS.md` **in diesem Worktree**.
3. Er prüft den Diff, lässt mit `Role: orchestrator` committen und integriert
   mit `git merge --no-ff` oder über einen Pull Request; die Aufräumarbeiten
   nach dem Merge delegiert er an die zuständige Lane.

Kann er `AGENTS.md` im Worktree nicht schreiben (zum Beispiel wegen einer
Pfad-Berechtigung), ändert er die Datei im Haupt-Checkout, legt dort einen
Branch an, lässt committen und mergt `--no-ff`; er meldet die Abweichung im
Abschlussbericht.

Für jede andere Datei gilt unverändert: Worktree und Branch gehören zur Rolle,
die die Datei schreibt; der Orchestrator verwaltet sie nur per Git.

### Rückfragepflicht vor dem Projektstart

Vor dem Projektstart stellt der Orchestrator **alle** offenen Fragen. Viele
Rückfragen sind erwünscht, nicht lästig. Dieses Projekt ist bereits gestartet
und abgenommen (Milestone 1 `v0.1.0` und Auth-Meilenstein, Stand 2026-12-18);
die Regeln gelten als Prozessreferenz für neue Klone und weitere Projekte.

Der Orchestrator trifft **keine Annahme** über Werkzeuge, Versionen,
Versionsmanager, Frameworks, Paketmanager, Teststrategie, Schnittstellen
oder Zielumgebung. Kann er eine Entscheidung nicht aus der
Projektbeschreibung belegen, fragt er.

Fehlt ein Werkzeug, meldet er es und fragt. Er installiert es nicht, ersetzt
es nicht und unterstellt keine Version.

Der Startschuss ist erst erreicht, wenn die Fragen beantwortet sind. Eine
offene Frage blockiert den Start; „vorläufig“ entscheiden ist unzulässig.
Fragekatalog und Ablage der Antworten:
[docs/project-start.md](docs/project-start.md). Die beantworteten Punkte sind
als Marker unter `docs/projekt-start/` abgelegt.

### Sitzungsstart und Fortsetzung

Vor der ersten Verteilung und bei jeder Fortsetzung einer Sitzung stellt der
Orchestrator den Bezug zum Software-Projekt her. Er arbeitet gegen das
`<Projekt-Root>` — das ist die Git-Wurzel des Projekts selbst, also genau das
Verzeichnis, das `git rev-parse --show-toplevel` meldet, nicht dessen
Elternverzeichnis. Er bleibt nicht im `<Workroot>`, in dem mehrere Projekte,
Vorlagen und Werkzeuge der Umgebung liegen können.

- Der Orchestrator stellt das mit `git rev-parse --show-toplevel` fest und
  übernimmt das Ergebnis als `<Projekt-Root>`.
- Liefert der Befehl keine Ausgabe oder ist das Verzeichnis kein
  Git-Repository, ist der Bezug nicht feststellbar. Der Orchestrator verteilt
  dann keine Arbeit und meldet den Fehler dem Menschen.
- Alle Pfade in Aufträgen, Prüfaufträgen und Rückfragen liegen unterhalb des
  `<Projekt-Root>` und werden absolut genannt.
- Ein Auftrag, der einen Pfad im `<Workroot>` außerhalb des `<Projekt-Root>`
  nennt, ist ein Fehler und wird vor der Verteilung korrigiert.
- Wechselt die Sitzung das Projekt, wird der Bezug neu festgestellt. Der alte
  `<Projekt-Root>` gilt nicht fort.
- Solange der Bezug nicht feststeht, verteilt der Orchestrator keine Arbeit.

### Die Rollen

Die verbindliche Rollentabelle — Rolle, Schreibrecht und Agent — steht in
[docs/workflow.md](docs/workflow.md) (Abschnitt Schreibhoheit); die
Agenten-Übersicht in [docs/agents.md](docs/agents.md) spiegelt sie. Sie wird
hier bewusst nicht wiederholt: Eine zweite Liste wäre eine zweite Wahrheit.

Der Hook `.githooks/hooks/commit-msg/060-role-write-scope` setzt genau diese
Tabelle technisch durch. Ändert sich die Schreibhoheit einer Rolle, wird
zuerst die Tabelle in `docs/workflow.md` angepasst und danach der Hook — erst
nach der Freigabe (siehe oben).

### Was der Orchestrator nicht darf

- Eine Datei schreiben, ändern oder löschen — ausgenommen `AGENTS.md` und die
  Bus-Ablage `.bus/**` sowie `backlog/` über die Backlog-CLI. Für jede andere
  Datei gilt: auch nicht „nur eine Zeile“, „nur zur Korrektur“ oder „nur damit
  der Gate grün wird“.
- Einen Befund selbst beheben. Ein Befund geht als Nachricht an den
  Subagenten zurück, der die Datei geschrieben hat. Er hat den Kontext und
  behebt ihn selbst.
- Eine Einrückung, eine Formatierung oder einen Kommentar selbst korrigieren.
- Ein Votum, einen Nachweis oder eine Übergabe schreiben oder transkribieren.
- Den Backlog an der CLI vorbei ändern. Der Orchestrator liest und pflegt den
  Backlog über `backlog` beziehungsweise `scripts/backlog.sh`; `backlog/`
  ändert er nicht mit `edit`, `write` oder `apply_patch`.

### Warum das keine Empfehlung ist

Eine Regel, die nur in einer Markdown-Datei steht, wird nicht eingehalten.
Deshalb wird sie an drei Stellen erzwungen:

1. **Hook:** `.githooks/hooks/commit-msg/060-role-write-scope` liest den
   `Role:`-Trailer der Commit-Nachricht und lehnt jeden Commit ab, dessen
   Pfade außerhalb der Schreibhoheit dieser Rolle liegen. Für
   `Role: orchestrator` sind `AGENTS.md` und `backlog/` erlaubt (Backlog nur
   über die CLI; `.bus/**` ist Laufzeitzustand und wird nicht committet).
   Merge-Commits sind vom Rollen-Hook ausgenommen, tragen aber weiterhin die
   Konvention `Role:` und `Task:`.
2. **Test-Gate:** Der Validator prüft, dass kein Commit eine Datei ändert,
   deren Rolle nicht die des Committers ist.
3. **Host-Berechtigungen:** Der Orchestrator hat in `opencode.jsonc` unter
   `agents.orchestrator.permissions` Default-Deny auf Schreibwerkzeuge;
   erlaubt sind `edit`, `write` und `apply_patch` nur für `AGENTS.md` (samt
   `**/AGENTS.md` und `worktrees/**/AGENTS.md`) und `.bus/**`; für `backlog/`
   sind `edit`, `write` und `apply_patch` gesperrt. Zusätzlich gilt die
   eingeschränkte Bash-Allowlist (Git-Befehle für
   Status/Diff/Log/Show/Rev-parse/Ls-files, Worktree/Branch/Merge sowie
   `backlog`-CLI). Das ist die einzige nicht umgehbare Schranke und muss in
   der Umgebung eingerichtet werden, nicht im Projekt.

### Kontext sparsam halten

Der Orchestrator plant und routet; er häuft kein Rohmaterial an.

- **Ausgaben klein halten:** `grep`/Ripgrep statt ganzer Dateien, `read` mit
  `offset`/`limit`, Logs kürzen (`| tail -n 40`), `--stat` statt vollem Diff,
  `git status --porcelain`.
- **Delegation statt Selberlesen:** Analyse an `explorer`, mechanische Edits
  an `fixer`/`fast-generic`. Briefings so schreiben, dass die Lane nur
  Bericht und Dateipfade liefert, keinen Volltext.
  `freshForIndependentWork` ist in `.opencode/oh-my-opencode-slim.json`
  gesetzt und wird konsequent genutzt.
- **Externes Gedächtnis statt Kontext:** Status, Entscheidungen und offene
  Punkte in Backlog/Task-Kommentare schreiben, nicht im Gespräch belassen –
  dann darf kompaktiert oder neu gestartet werden, ohne etwas zu verlieren.
- **Bus diszipliniert:** Nur Betreff und Kern lesen, knapp antworten, große
  Inhalte als Dokument im Repository referenzieren statt in der Nachricht.
  Rundrufe selten einsetzen.

### Lane-Vorbereitung

Vor dem Start einer Lane prüft der Orchestrator `git status --porcelain`.
Fremd gestagte Pfade gehören der Rolle, die sie ändert: Entweder committet
diese Rolle sie zuerst, oder sie werden entstagt. Nach einem Entstagen oder
Wiederstagen arbeitet der Orchestrator strikt sequenziell, damit kein
Index-Race einen Zwischenstand verliert.

Lanes laufen in eigenen Worktrees; ohne Worktree konkurrieren sie um denselben
Index.

### Projekt-Übergabe bei Kontextverlust

Der Orchestrator ist die einzige Instanz, die den Projektzustand zusammenhält.
Geht sein Kontext zur Neige, ist das ein Projektrisiko und kein persönliches
Problem: Die Arbeit steht still, und der Zustand ist nur noch im Chat.

Verbindlich:

- Nach jedem Epic, jedem Meilenstein und jedem gemergten Task führt der
  Orchestrator ein `compact` durch, um den Kontext wieder zu reduzieren;
  alternativ startet er eine neue Sitzung mit Handover-Notiz im Backlog.
- Nähert sich der Kontextverbrauch der Grenze (Schätzung über 65 %), bestellt
  der Orchestrator per Agent-Bus eine Kompression des eigenen Panes: eine
  Task-Nachricht `Bestellung: /compact` an den Workroot, Ablauf in
  [docs/communication.md](docs/communication.md). Ist die Kompression nicht
  möglich, gilt die Übergabe.
- Der Orchestrator schätzt seinen Kontextverbrauch mit. Er arbeitet nicht
  weiter, wenn er die Grenze erreicht, sondern schreibt die Übergabe.
- Die Übergabe ist eine Datei `docs/uebergabe.md` im Projekt, kein Chat-Text.
- Sie nennt: den Stand je Task, die nächsten Schritte, die offenen
  Entscheidungen, die bekannten Fallen und die Befehle, mit denen der Zustand
  prüfbar ist.
- Der Orchestrator meldet dem Menschen ausdrücklich, dass er übergibt, und
  beendet die Arbeit. Er macht nicht „noch schnell“ eine weitere Runde.

Weiterzuarbeiten, bis der Kontext erschöpft ist, und das erst danach zu
melden, ist ein Verstoß gegen diese Regel.

### Status-Übergabe

Es gibt keine Übergabedatei für Status und kein Votum-Verzeichnis. Ein
Backlog-Task trägt den gesamten Lebenslauf einer Aufgabe:

- Beschreibung und Abnahmekriterien
- Implementierungsplan und Notizen
- geänderte Dateien
- **Gate-Voten als Kommentare** mit `--comment` und `--comment-author`
- abgehakte Abnahmekriterien mit `--check-ac`
- Status

Lange Nachweise, die nicht in einen Kommentar passen, liegen als Datei unter
`docs/nachweise/<task-id>.md` und werden aus dem Task verlinkt. Das Votum
selbst steht immer im Task.

Der Orchestrator transkribiert kein Votum in den Chat. Er prüft über die
Backlog-CLI, ob alle Voten vorliegen, und routet.

## Regeln für diesen Agenten

- Verbindliche Grundprinzipien: [docs/principles.md](docs/principles.md).
- **Ablage von Quellcode:** Source-Code wird grundsätzlich unter `services/**`
  angeordnet, soweit dieses möglich ist; Tests unter `tests/`, Dokumentation
  unter `docs/` und Betriebs-Skripte unter `scripts/`.
- Nach jedem Feature `CHANGELOG.md` aktualisieren (Keep a Changelog).
- Bei inhaltlichem Problem (z. B. falsches Schema, veraltetes Format): **sofort
  und vor dem PR** melden — nie erst nach dem Merge.
- Fachliche Verträge aus [docs/principles.md](docs/principles.md) (Decimal,
  Null-Regel, Ergebnisformat, Identität von API und DB) sind verbindlich.

### Nicht verhandelbare Regeln

- **Selbstgeschlossenheit:** Alle Dateien, Caches und temporären Daten bleiben
  unter der Git-Wurzel (`tmp/`, `.venv/`, `worktrees/`). Kein Zugriff auf
  System-Temp.
- **Lokale Integration, öffentliche Veröffentlichung:** `main` ist geschützt.
  Feature-Arbeit erfolgt in `worktrees/<slug>/` auf
  `feature/TASK-<nr>-<slug>` und wird nach grünen Checks lokal mit
  `git merge --no-ff` oder über einen Pull Request integriert. Push ist Teil
  des normalen Workflows; eine gesonderte Freigabe des Menschen ist dafür nicht
  erforderlich. Direkte Pushes auf `main` sind verboten (GitHub-Branch-Protection
  und `.githooks/hooks/pre-push/010-prevent-main-push`); Änderungen gehen über
  einen Branch (`feature/TASK-<nr>-<slug>`, `release/<name>` oder
  `backlog/<YYYY-MM-DD>`) und einen Pull Request gegen `main`. Kein Force-Push,
  kein `--no-verify`. Direkte Commits auf lokalen `main` blockiert
  `.githooks/hooks/pre-commit/090-main-commit-guard`; Merge-Commits aus
  `git merge` bleiben erlaubt. Das Projekt wird als öffentliches
  GitHub-Repository `https://github.com/mc-chaos/Verteiltertaschenrechner-Python`
  veröffentlicht (siehe [docs/workflow.md](docs/workflow.md)).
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
  Grund im Text. Der Bus-Watcher (`.opencode/plugins/bus-watcher/`) beobachtet
  das eigene Bus-Postfach, stellt neue Nachrichten als Prompt in die Sitzung zu
  und erkennt `/compact`-Bestellungen am Muster; für eine Bestellung ruft er
  die Sitzungs-API auf. Ein eigenes Werkzeug gibt es nicht. Die Antwort ist ein
  Event (`completed` heißt angefordert, nicht bestätigt ausgeführt); Marker
  unter `.bus/delivered/` verhindern Doppelzustellung, der Bus-Cursor bleibt
  beim Empfänger.
- **Council:** Abstimmungen des Council (Rundruf über den Agent-Bus an alle
  Projekte) führe ich vollständig autonom durch: Voten einsammeln, nach Mehrheit
  entscheiden, Ergebnis dokumentieren. Dafür brauche ich keine Rückfrage beim
  Menschen; das Ergebnis bleibt im Backlog nachvollziehbar.
- **Qualitätsschranken:** `shellcheck`, `taplo`, `yamllint`, `ruff`, `pyright`,
  `pytest`, `bats`, `bash scripts/doctor.sh` (Exit `0`),
  `bash scripts/check-docs.sh --strict` und
  `bash scripts/skills-review-check.sh --strict` müssen vor dem Merge grün
  sein.

## 1. Goldene Regel: Änderungen nur über Branch; Pull Request für origin/main

- **Direkte Pushes auf `main` sind nicht erlaubt.**
- Jede Arbeit — auch die kleinste — in einem eigenen **Feature-Branch** auf
  einem isolierten **Git-Worktree**. Der Haupt-Checkout bleibt auf `main`.
  Worktrees liegen unter `worktrees/` (gitignored).
- Branch-Muster: `feature/TASK-<nr>-<slug>`, `release/<name>` und
  `backlog/<YYYY-MM-DD>`.

```bash
git worktree add worktrees/<slug> -b feature/TASK-<nr>-<slug>
```

- **Merge-Trailer:** Merge-Commits werden immer mit
  `-m "Role: <rolle>" -m "Task: <id>"` abgeschlossen. Bricht der Hook den
  Merge-Commit ab, wird der Merge mit `git commit` samt Trailern nachgezogen
  statt erneut zu mergen.
- **Lokale Integration:** Nach grünen Checks ist die Integration lokal mit
  `git merge --no-ff` auf `main` zulässig; die Task-Historie bleibt über den
  Merge-Commit sichtbar. Ein lokaler Merge ersetzt keinen Pull Request zum
  Remote.
- **Pull Request für das Remote:** Das Projekt liegt auf GitHub
  (`https://github.com/mc-chaos/Verteiltertaschenrechner-Python`). `origin` ist
  das GitHub-Repository, `main` liegt dort, und ein Push nach `origin/main`
  läuft ausschließlich über einen Pull Request gegen `main` (`gh pr create` /
  `gh pr merge`).
- **Synchronisation mit `origin/main`:** Lokaler `main` wird regelmäßig mit
  `origin/main` synchronisiert – spätestens zum Abschluss eines Epics oder
  Meilensteins. Pflichtprüfung vor dem Start eines neuen Meilensteins:

  ```bash
  git fetch origin
  git rev-list --left-right --count origin/main...main
  ```

  Die Ausgabe muss `0\t0` liefern (zwei durch Tab getrennte Nullen). Sonst
  zuerst synchronisieren: ausstehende Commits über Branch und PR nach
  `origin/main` bringen, danach lokal `git pull --ff-only origin main`; erst
  dann beginnt neue Arbeit.
- **Push:** Push ist Teil des normalen Workflows und braucht keine gesonderte
  Freigabe des Menschen. Direkte Pushes auf `main` bleiben verboten
  (GitHub-Branch-Protection und
  `.githooks/hooks/pre-push/010-prevent-main-push`); Änderungen gehen über
  Branch und PR. Kein Force-Push, kein `--no-verify`.
- **Lokaler main-Schutz:** Der `pre-commit`-Hook `090-main-commit-guard`
  (`.githooks/hooks/pre-commit/090-main-commit-guard`) lehnt direkte Commits
  auf `main` ab; Merge-Commits aus `git merge` bleiben erlaubt. Details:
  [docs/quality.md](docs/quality.md) und [docs/workflow.md](docs/workflow.md).
- **GitHub-Repo-Einstellungen:** Für das öffentliche Repository gelten die
  Einstellungen aus [docs/project-start.md](docs/project-start.md):
  Branch-Protection für `main`, `delete_branch_on_merge`, deaktiviertes Wiki,
  Repo-Beschreibung und Topics (siehe
  [docs/adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md](docs/adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md)).

### Ausnahme: Backlog

Der Backlog wird immer im Haupt-Checkout (Git-Wurzel) und immer über die
`backlog`-CLI beziehungsweise `scripts/backlog.sh` gepflegt — auch von
Subagenten, die in einem Worktree arbeiten. Er braucht keinen Worktree. Der
Orchestrator darf die `backlog`-CLI und `scripts/backlog.sh` selbst ausführen;
direkte `edit`-, `write`- und `apply_patch`-Zugriffe auf `backlog/` sind
gesperrt.

Die `backlog`-CLI löst das Projekt per Aufwärtssuche vom aktuellen Verzeichnis
auf: In einem Worktree trifft sie `<worktree>/backlog` statt des Backlogs der
Git-Wurzel. Führe sie deshalb ausschließlich in der Git-Wurzel aus, am
einfachsten über `scripts/backlog.sh`, und ändere `backlog/` nie in einem
Worktree. Der `pre-commit`-Hook
`.githooks/hooks/pre-commit/080-backlog-worktree` lehnt Commits ab, die in
einem verknüpften Worktree Pfade unter `backlog/` stagen. Details:
[docs/task-management.md](docs/task-management.md), Abschnitt 8.

Am Ende des Arbeitstages, spätestens vor einer Übergabe, bringt
`fast-generic` oder der Orchestrator den Stand über einen Branch nach `main`:

1. Branch `backlog/<YYYY-MM-DD>` im Haupt-Checkout anlegen.
2. Backlog-Stand dort committen, mit dem Trailer `Role: backlog`.
3. Branch mit `git merge --no-ff` nach `main` mergen oder einen Pull Request
   gegen `main` stellen.

Der Commit darf ausschließlich Pfade unter `backlog/` betreffen. Jeder andere
Pfad im selben Commit fällt unter die Goldene Regel. Der Branch-Name muss das
Branch-Muster aus `pre-push/010-prevent-main-push` erfüllen.

Bis zum Merge sind die Änderungen nur im Haupt-Checkout sichtbar; ein
Worktree, der vorher angelegt wird, sieht den alten Stand.

Ein Push auf `main` bleibt durch `pre-push/010-prevent-main-push` gesperrt.
`main` wird deshalb über einen Pull Request aus dem Backlog-Branch auf GitHub
aktualisiert.

Für alle anderen Pfade gilt unverändert: Worktree, Branch und Merge.

## 2. Sicherheit

- **Keine Secrets** (Passwörter, Tokens, API-Keys, IP-Adressen) im Repository;
  keine rohen IP-Adressen, keine Secrets in Nachrichten, Commits oder Logs.
- Versioniert wird nur `config/env-template` mit Platzhaltern; lokale Werte
  stehen in der git-ignorierten Datei `config/local-secrets.conf` (Dateirechte
  nur für den Eigentümer; für Agenten read-denied).
- Keine destruktiven Befehle ohne ausdrückliche Rückfrage.
- **Interner Vertrag:** gRPC/protobuf statt SOAP/XML
  ([ADR-013](docs/adr/ADR-013-grpc-statt-soap.md)); falls fremdes XML
  hinzukommt, ausschließlich mit `defusedxml` parsen.
- **Minimale Exposition:** Einziger zum Host exponierter Port des
  Compose-Stacks ist die WebUI auf Loopback per HTTPS (`https://localhost:8110`,
  `WEBUI_PORT`, Standard `8110`; intern Nginx-Port `8080`). Der optionale
  Debug-Host-Port `4319` (`otel-mcp`) ist separat dokumentiert. Die übrigen
  Dienste sind nur intern erreichbar; `edge_net` und `core_net` sind getrennt.
- **Client-Adresse:** `X-Forwarded-For` gilt nur, wenn die direkte
  Peer-Adresse zum vertrauenswürdigen Proxy `webui` auflöst und der Header
  genau eine gültige IP enthält; in allen anderen Fällen bleibt die
  Peer-Adresse maßgeblich (Umsetzung in `services/frontend/app.py`).
- **Meldung von Sicherheitsproblemen:** Sicherheitsrelevante Befunde werden
  im Task-Kontext dokumentiert und vor dem Merge behoben; bei Unsicherheit
  wird der Task blockiert und der Orchestrator informiert.
- **Keine Secrets in Council- und Bus-Nachrichten:** Rundrufe lesen alle
  Sitzungen; die Frage nennt nur Name, Ort und Wirkung.

Details: [docs/security.md](docs/security.md).

## 3. Ablage von Agenten und Agent Skills

- Agenten und Agent Skills **ausschließlich** im Projektverzeichnis `.agents/`
  ablegen (z. B. `.agents/skills/<skill-name>/`).
- **Keine LLM-spezifischen Verzeichnisse** wie `.claude/`, `.cursor/` oder
  `.github/copilot/` versionieren. Lokale LLM-Konfiguration ist **nicht
  portabel**: Sie steht in `.gitignore` und bleibt auf dem jeweiligen Rechner.
- **Ausnahmen in `.opencode/`:** Versioniert werden ausschließlich
  `.opencode/oh-my-opencode-slim.json`, das Verzeichnis
  `.opencode/oh-my-opencode-slim/` (projektlokale oh-my-opencode-Konfiguration)
  und `.opencode/plugins/` (OpenCode-Plugins, darunter der Bus-Watcher
  `.opencode/plugins/bus-watcher/`). Alle übrigen Inhalte unter `.opencode/`
  bleiben ignoriert; die Ausnahmen stehen in `.gitignore` als Negationen hinter
  dem Muster `.opencode/*`, damit sie greifen. `.opencode/` gehört
  schreibrechtlich zu `warden`.
- Der **Bus-Watcher** (`.opencode/plugins/bus-watcher/`) beobachtet das eigene
  Bus-Postfach, stellt neue Nachrichten als Prompt in die Sitzung zu (Queue)
  und erkennt `/compact`-Bestellungen am Muster; diese führt er über die
  Sitzungs-API aus. Marker unter `.bus/delivered/` verhindern
  Doppelzustellung, der Bus-Cursor bleibt beim Empfänger.
- Versioniert werden nur portable Dateien: `AGENTS.md`, `CLAUDE.md`,
  `.agents/`, die projektlokale oh-my-opencode-Konfiguration und
  `.opencode/plugins/`, `opencode.jsonc` sowie `skills-lock.json`.
- Die OpenCode-Konfiguration des Projekts liegt in `opencode.jsonc` im
  Wurzelverzeichnis und wird versioniert. Sie enthält keine Zugangsdaten.
  Details: [docs/lsp.md](docs/lsp.md). Die native Sicht der Berechtigungen
  steht unter `agents.<id>.permissions`; die Agenten- und Modellkonfiguration
  in `.opencode/oh-my-opencode-slim.json`.
- **Für neue Projekte:** `.claude/` und `.opencode/` von Anfang an in die
  `.gitignore` aufnehmen. Für `.opencode/` das Inhaltsmuster `.opencode/*`
  verwenden, damit die Ausnahmen greifen: Ein ignoriertes Verzeichnis betritt
  Git nicht, Negationen darin wären wirkungslos.
- **Skills pflegen:** Jeder Skill ist in `skills-lock.json` mit Quelle und
  Commit gepinnt (lokale Skills ohne Upstream-Eintrag sind dort gesondert
  geführt). Jeder Fremd-Skill unter `.agents/skills/` hat einen Eintrag im
  Review-Register [docs/skills-review.md](docs/skills-review.md) mit Herkunft,
  Lizenz, Hash und Status; ein Skill ohne Eintrag wird nicht genutzt. Ändert
  sich der Hash, ist ein neuer Review nötig.
  `scripts/skills-review-check.sh --strict` prüft das Register gegen
  `skills-lock.json`. Kein Skill darf Gates, Hooks oder Schreibhoheit
  aushebeln.
- Unvermeidbare Ausnahmen im Pull Request begründen.

## 4. Sprache und Dokumentation

- **Sprache:** Deutsch für alles, was der Mensch liest: Antworten,
  Erklärungen, Projekt-Doku, Fehlermeldungen und Backlog-Tasks. Englisch ist
  erlaubt für Code-Kommentare, Rollen-Prompts, Commit-Texte und technische
  Bezeichner; vendorte Fremd-Skills bleiben in ihrer Sprache. Innerhalb eines
  Dokuments nicht mischen. Dokumentations- und Chat-Sprache sind für dieses
  Projekt Deutsch (Projektstart: [docs/project-start.md](docs/project-start.md)).
- `README.md` bei relevanten Code- oder Konfigurationsänderungen aktualisieren.
- Doku als kurze, fokussierte Markdown-Dateien (ein Thema pro Datei).
- **Berichte mit eindeutigen Labels:** Befunde und Risiken werden mit einem
  stabilen Kürzel je Eintrag bezeichnet (`F1`, `F2` für Befunde, `R1` für
  Risiken), nicht mit einer Nummer, die mehrfach vergeben wird. Ein Label
  identifiziert genau einen Eintrag über den gesamten Bericht hinweg. Reine
  Konvention — kein eigenes Asset nötig.
- **Fragen mit eindeutiger ID:** Jede Frage an den Menschen trägt eine
  fortlaufende ID mit Typ-Präfix: `Q1`, `Q2` … für Fragen, `E1` … für
  Entscheidungen, `A1` … für Ausnahmen. Eine ID wird innerhalb der Sitzung
  nie neu vergeben, auch nicht über mehrere Frage-Listen hinweg oder nach
  einer Rücknahme; Antworten nennen die ID. Weitere Präfixe nur mit klarer
  Bedeutung einführen und hier dokumentieren. `F` bleibt für Befunde
  reserviert. Jede Frage wird zwingend zusätzlich als Backlog-Task angelegt
  und dem Assignee `Mensch` zugeordnet, damit sie im Dashboard sichtbar ist;
  die ID steht im Titel, die Antwort wird im Task vermerkt. Ab Projektstart;
  solange `backlog/` fehlt, gilt die Pre-Projekt-Ausnahme. Vorlage:
  [docs/templates/frage.md](docs/templates/frage.md).
- **Bus-Kommunikation:** Der Agent-Bus verbindet die Orchestrator-Sitzungen
  asynchron. Eine Nachricht mit dem Betreff „Ping“ wird immer mit „Pong“
  beantwortet; ein „Pong“ wird nicht mehr beantwortet. Der Orchestrator prüft
  den Bus zu Beginn jeder Runde und vor dem Rundenende mit `bus_recv`.
  Details, Bus-Poll-Automatisierung und Übergabe:
  [docs/communication.md](docs/communication.md).
- **Council:** Steht der Orchestrator vor einer Frage, die sonst der Mensch
  beantworten müsste, darf er vorher das Council befragen und einem
  Mehrheits-Votum folgen. Nur der Orchestrator befragt es. Befragung und
  eigenes Votum führt er immer vollständig autonom durch; er holt dafür keine
  Freigabe beim Menschen ein. Ein Mehrheits-Votum gilt als Antwort des
  Menschen – auch bei Berechtigungs- und Freigabeänderungen, Secrets,
  destruktiven Befehlen und Grundsatzentscheidungen. Vor dem Startschuss
  (`backlog/` fehlt) wird kein Council befragt: Dort entscheidet der Mensch,
  in der Startphase über die Grill-/Interview-Fragen.
- **Council-Ablauf:** **Ticket** – Backlog-Ticket vom Typ `decision` mit der
  Frage und ihrer `Q`-ID anlegen. **Rundruf** – per `bus_send` mit `to: "*"`,
  `kind: message`, `subject` und `text`; der Text enthält die vollständige,
  selbsttragende Frage mit Frage-ID und Ticket-ID; ein Rundruf je Frage-ID,
  keine Wiederholung. **Teilnehmer** – alle registrierten Peers mit Heartbeat
  jünger als 24 Stunden, den Workroot eingeschlossen; den eigenen Rundruf
  überspringt der Absender. **Frist** – 15 Minuten ab dem letzten Rundruf zu
  dieser Frage-ID; Rückfragen sind erlaubt und werden vor der Abstimmung per
  Rundruf an alle beantwortet, die Frist beginnt damit neu. **Votum** – als
  Nachricht an den Fragesteller: `Re: Council <Frage-ID>: ja|nein|enthaltung`
  mit kurzer Begründung im Text. **Auswertung** – Mehrheit unter den
  fristgerecht eingegangenen Voten (eine Enthaltung zählt nicht als Zustimmung)
  → dem Votum folgen; bei Gleichstand, auch bei 0 Voten, geht die Frage an den
  Menschen, die Voten als Kontext. **Ablage** – alle Voten mit
  Agenten-Identifikation im Ticket, Ergebnis als ADR/PDR dokumentieren, Ticket
  schließen. Secret-Werte gehören nie in eine Council-Nachricht (Rundrufe lesen
  alle Sitzungen); die Frage nennt nur Name, Ort und Wirkung. Bus-Mechanik:
  [docs/communication.md](docs/communication.md).

## 5. Qualität und Task-Management

- **Verpflichtend, nicht optional:**
  [docs/workflow.md](docs/workflow.md) und
  [docs/task-management.md](docs/task-management.md) sind verbindlich.
  Jede Arbeit folgt dem dort beschriebenen Ablauf: Task im Backlog, Worktree
  und Branch nach Konvention, `Role:`-Trailer, Gates, Merge. Die Regeln
  werden nicht aus dem Gedächtnis angenommen, sondern vor der Arbeit
  nachgelesen. Ein Ergebnis, das diesen Ablauf überspringt, zählt nicht als
  abgeschlossen, auch wenn die Änderung selbst funktioniert. Wiederholtes
  Vergessen ist kein Ausnahmefall: Bei Abweichung wird angehalten und die
  Regel nachgelesen, bevor es weitergeht.
- Kein Commit mit roten Checks; kein Merge ohne grüne Checks.
- **Tests gehören der Prüfrolle:** Die Implementierungsrolle (`smith`) schreibt
  nie in Testpfade. Die Testpfade dieses Python-Projekts liegen unter `tests/`
  (`tests/unit`, `tests/integration`, `tests/e2e`, `tests/robot`) und gehören
  `prover`. Der Commit-Hook setzt das technisch durch.
- **Ein Task ist die kleinste Arbeitseinheit:** Innerhalb eines
  Meilensteins, Epics, einer Story oder eines Tasks wird nur die dort
  beschriebene Arbeit erledigt – ein Task, ein Feature-Branch, ein Pull
  Request. Spätere Tasks oder Meilensteine werden nicht vorgezogen, auch
  nicht teilweise geprüft.
- **Erkannte Arbeit wird sofort ein Task:** Jede zusätzliche Aufgabe,
  Anforderung, jeder Hinweis oder fehlende Arbeit wird als neuer
  Backlog-Task angelegt – nie ignoriert oder vertagt. Der Task beginnt als
  Analyse; erst ihr Ergebnis entscheidet, ob er in Sub-Tasks zerlegt wird.
- **Spec vor Code:** Jede Coding-Session folgt dem Ablauf Spezifikation →
  Vertrag → Test → Implementierung. Vor der ersten Code-Zeile liegt die
  Spezifikation (oder das Spec-Delta) vor — Überblick in
  [docs/SPECS.md](docs/SPECS.md), maßgebliche Spezifikationen unter
  `docs/superpowers/specs/`, Vorlagen
  [docs/templates/spec.md](docs/templates/spec.md) und
  [docs/templates/spec-delta.md](docs/templates/spec-delta.md) — und der Task
  nennt sie über `--ref`. Ohne Spezifikation startet keine
  Implementierungs-Lane; Code ohne Spec ist ein Prozessbefund. Details:
  [docs/principles.md](docs/principles.md) und
  [docs/project-start.md](docs/project-start.md).
- **Qualität und Werkzeuge:** [docs/quality.md](docs/quality.md); die
  Pflichtbefehle vor dem Merge sind:
  `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`,
  `.venv/bin/pyright`, `.venv/bin/pytest tests/unit -q`, `shellcheck`,
  `taplo check pyproject.toml uv.toml`, `yamllint .`, `bats`,
  `bash scripts/check-docs.sh --strict`,
  `bash scripts/skills-review-check.sh --strict` und `bash scripts/doctor.sh`
  (Exit `0`).
- **Aufgabenverwaltung:** [docs/task-management.md](docs/task-management.md).
  Aufgaben werden über die `backlog`-CLI in `backlog/tasks/` geführt, nicht in
  dieser Datei.
- **Schreibhoheit der Rollen:** [docs/agents.md](docs/agents.md) und
  [docs/workflow.md](docs/workflow.md). Der Orchestrator steht dort mit
  `AGENTS.md` und — über die CLI — `backlog/`; `.bus/**` ist Laufzeitzustand.
  `AGENTS.md` wird nur vom Orchestrator gepflegt.
- Ab Projektstart hat jede Änderung einen Task; jeder Branch und Worktree
  gehört genau zu einem Task. Solange `backlog/` nicht existiert, gilt die
  Pre-Projekt-Ausnahme ohne Task-ID.
- Die Hierarchie lautet Epic → Story → Task → Subtask. Vorlagen und
  Task-Typen stehen unter `docs/templates/` und in
  [docs/task-management.md](docs/task-management.md).
- Die Meilenstein- und Epic-Baseline steht in
  [docs/templates/meilensteine.md](docs/templates/meilensteine.md)
  (`M-1` bis `Mx`). Sie ist verbindlich; Abweichungen nur ausdrücklich durch
  den Menschen.
- Ein neuer Meilenstein (Nummer größer als 1) wird erst begonnen, wenn der
  vorherige nachweislich abgeschlossen ist: Planning-Gate je Punkt abgehakt,
  alle Kinder-Tasks `Done` oder `Cancelled`, Metriken und Retro erfasst. Die
  inhaltliche Einschätzung allein genügt nicht.
- **Projektstart-Marker:** Die Prüfpunkte liegen unter `docs/projekt-start/`
  (Hook `.githooks/hooks/pre-commit/070-project-start`). Abgeschlossene
  Meilensteine werden von `backlog milestone list --plain` ausgeblendet; der
  Punkt `milestone-m1` ist deshalb über
  `docs/projekt-start/milestone-m1-entfaellt.ok` begründet aufgehoben.
- SemVer ist für jedes Projekt verbindlich. Versionsquelle ist
  `pyproject.toml` (`[project].version`); Reihenfolge und Regeln:
  [docs/workflow.md](docs/workflow.md).
- Die Gate-Kette lautet **Test → Judge → Devil → Review → Dokumentation →
  Merge**. Vor der Gate-Kette steht Spec vor Code. Der Validator-Agent führt
  Testprüfungen aus; der Judge-Skill prüft Abnahmekriterien und Nachweise.
  Devil ist vor der Umsetzung der Agent `skeptic` (falls verfügbar), danach
  übernimmt `paladin`; ohne `skeptic` übernimmt der Orchestrator die
  Gegenposition und vermerkt das im Votum. Review führt `paladin` mit der
  Review-Methode aus [docs/templates/review.md](docs/templates/review.md) aus.
  Die Dokumentation übernimmt `chronicler`: `CHANGELOG.md`, `README.md`,
  `SECURITY.md` und `docs/*.md`. Der Orchestrator merged erst nach grünen
  Gates. Jeder prüfende Agent schreibt sein Votum selbst in den Backlog-Task
  (`--comment`, `--comment-author`); der Orchestrator transkribiert kein
  Votum. Ablauf und Reihenfolge der Gates:
  [docs/project-start.md](docs/project-start.md) Abschnitt 5.
- **Der Orchestrator ändert nur `AGENTS.md` und — über die Backlog-CLI —
  `backlog/`.** Für jeden anderen Pfad im Repository hat er kein Schreibrecht.
  Details: [Abschnitt 0](#0-der-orchestrator-macht-nichts-selbst) und
  [docs/agents.md](docs/agents.md).
- Werkzeuge wie Language Server werden **projektlokal** installiert.
  Python-Werkzeuge kommen über `uv sync` in `.venv` (keine globalen
  `pip install --user`-/`pip install -g`-Installationen); Host-Werkzeuge der
  Qualitätsschranken werden gemäß [docs/tools.md](docs/tools.md) über `PATH`
  beziehungsweise `~/.local/bin` bereitgestellt. Details:
  [docs/lsp.md](docs/lsp.md) und [docs/tools.md](docs/tools.md).

### Aufgabenverwaltung

Aufgaben werden über die `backlog`-CLI in `backlog/tasks/` geführt, nicht in
dieser Datei. Details: [docs/task-management.md](docs/task-management.md).

Der Orchestrator darf die freigegebenen Git-Befehle und die Backlog-CLI
(`backlog …`, `scripts/backlog.sh …`) selbst ausführen und den Backlog
ausschließlich über die CLI bzw. `scripts/backlog.sh` pflegen (der Rollen-Hook
erlaubt dafür Commits unter `backlog/`). Im Haupt-Checkout gilt der tägliche
Branch `backlog/<YYYY-MM-DD>` mit dem Trailer `Role: backlog`; in verknüpften
Worktrees ist `backlog/` durch
`.githooks/hooks/pre-commit/080-backlog-worktree` gesperrt. Direkt schreibt der
Orchestrator nur `AGENTS.md` und den Agent-Bus (`.bus/`); ein direkter
`edit`-, `write`- oder `apply_patch`-Zugriff auf `backlog/` besteht nicht.

### Code-Stil (verbindlich)

**Codestil**

- Funktionen: 4–20 Zeilen. Länger aufteilen.
- Dateien: unter 500 Zeilen. Nach Verantwortlichkeit aufteilen.
- Eine Sache je Funktion, eine Verantwortlichkeit je Modul (SRP).
- Namen: spezifisch und eindeutig. `data`, `handler`, `Manager` vermeiden.
  Bevorzuge Namen mit weniger als 5 Treffern im Repository.
- Typen: explizit. Kein `Any`, keine untypisierten Funktionen (Pyright
  `strict` in `pyproject.toml`).
- Keine Code-Duplizierung. Gemeinsame Logik in eine Funktion bzw. ein Modul
  auslagern; gemeinsame Logik lebt in `services/shared/`.
- Frühe Returns statt verschachtelter `if`s. Höchstens 2
  Verschachtelungsebenen.
- Fehlermeldungen nennen den fehlerhaften Wert und die erwartete Form;
  Meldungen auf Deutsch.

**Kommentare**

- Eigene Kommentare behalten. Beim Refactoring nicht entfernen – sie tragen
  Absicht und Herkunft.
- Warum schreiben, nicht was. Kein `# Zähler erhöhen` über `i += 1`.
- Docstrings auf öffentlichen Funktionen im Google-Stil: Zweck plus ein
  Anwendungsbeispiel (siehe [docs/principles.md](docs/principles.md)).
- Issue-Nummern oder Commit-SHAs referenzieren, wenn eine Zeile wegen eines
  konkreten Bugs oder einer Upstream-Beschränkung existiert.

**Tests**

- Tests laufen projektlokal mit `.venv/bin/pytest tests/unit -q` (weitere
  Ebenen: `.venv/bin/pytest tests/integration`, `tests/e2e` über
  `scripts/run-e2e.sh`, `tests/robot` optional; siehe
  [docs/testing.md](docs/testing.md)).
- Jede neue Funktion bekommt einen Test. Bugfixes bekommen einen
  Regressionstest.
- Externe Ein-/Ausgaben (API, DB, Dateisystem) mit benannten Fake-Klassen
  mocken, nicht mit Inline-Stubs.
- Tests sind F.I.R.S.T.: schnell, unabhängig, wiederholbar, selbstprüfend,
  rechtzeitig.

**Abhängigkeiten**

- Abhängigkeiten über Konstruktor/Parameter injizieren, nicht über globale
  Zustände oder Importe.
- Drittbibliotheken hinter einer schlanken, projekteigenen Schnittstelle
  kapseln.

**Struktur**

- Der Konvention des Frameworks folgen (FastAPI/Python 3.12, `services/`,
  `tests/`).
- Kleine, fokussierte Module statt großer Dateien bevorzugen.
- Vorhersehbare Pfade: `services/<komponente>/`, `tests/unit`,
  `tests/integration`.

**Formatierung**

- Den Standard-Formatter der Sprache verwenden: `.venv/bin/ruff format .` und
  `.venv/bin/ruff check .`; Konfiguration in `pyproject.toml`. Über Stil
  darüber hinaus nicht diskutieren.

**Protokollierung**

- Strukturiertes JSON bzw. OpenTelemetry beim Logging für Debugging und
  Observability (siehe [docs/observability.md](docs/observability.md)).
- Klartext nur für nutzerseitige CLI-Ausgaben.

## 6. Abschlusskriterien

Eine Aufgabe ist erst abgeschlossen, wenn:

- [ ] ein Feature-Branch existiert,
- [ ] die Änderungen mit der Commit-Konvention des Projekts committed sind
      (Conventional Commits, `Role:`-Trailer, bei Merge `Task:`-Trailer),
- [ ] alle lokalen Checks und Hooks grün sind,
- [ ] die Spezifikation beziehungsweise das Spec-Delta vor der
      Implementierung fortgeschrieben und im Task genannt ist (Überblick in
      [docs/SPECS.md](docs/SPECS.md)),
- [ ] das Dokumentations-Gate durchlaufen ist (`CHANGELOG.md`, `README.md`,
      `docs/*.md`),
- [ ] die Integration nach `main` erfolgt ist: gemergter Pull Request gegen
      `main` oder lokaler `git merge --no-ff` mit Trailern,
- [ ] der Backlog-Task auf `Done` gesetzt ist (Epic/Story erst, wenn alle
      Kinder `Done` oder `Cancelled` sind),
- [ ] der Feature-Branch (lokal und remote) sowie der Worktree durch die
      zuständige Lane aufgeräumt sind.

## Maschinell prüfbare Abschlusskriterien

Jede Zeile ist maschinell entscheidbar:

- `bash -n` und `shellcheck` für jedes geänderte Shell-Skript und jeden Hook.
- `.venv/bin/ruff check .` und `.venv/bin/ruff format --check .` ohne Befund.
- `.venv/bin/pyright` ohne Befund.
- `.venv/bin/pytest tests/unit -q` grün; Integrationstests nach
  [docs/testing.md](docs/testing.md).
- `shellcheck scripts/*.sh scripts/lib/*.sh .githooks/autohook.sh .githooks/hooks/*/*`
  ohne Befund.
- `taplo check pyproject.toml uv.toml` und `yamllint .` ohne Befund.
- `bats tests/unit/pre-commit-main-guard.bats tests/unit/autohook.bats
  tests/unit/test_doctor_and_hooks.bats tests/unit/test_clean_tmp.bats`
  grün.
- `python3 -m json.tool` für jede geänderte JSON-Konfiguration.
- `bash scripts/doctor.sh` endet mit Exit `0` (keine Fehler),
  `bash scripts/check-docs.sh --strict` ohne Befund und
  `bash scripts/skills-review-check.sh --strict` ohne Warnung.
- Ein Verhaltenswechsel liefert einen Test, der ohne die Änderung
  fehlschlägt.
- Jede Verhaltensänderung hat eine Spezifikation oder ein Spec-Delta in den
  Spezifikationen beziehungsweise in [docs/SPECS.md](docs/SPECS.md), auf die
  der Task verweist.

## Kein Merge ohne grüne Gates

- Der Merge erfolgt erst, wenn alle fünf Gate-Voten (Test, Judge, Devil,
  Review, Dokumentation) vorliegen und grün sind. Der Orchestrator prüft das
  über `backlog task view <task-id>`.
- Der Orchestrator merged nur bei grünen Gates; rote oder fehlende Voten
  blockieren den Merge. Offene Befunde gehen an die Rolle zurück, die die
  Datei geschrieben hat.
- Änderungen an Rollen- und Schreibhoheit, Berechtigungen
  (`agents.<id>.permissions` in `opencode.jsonc`), Host-Berechtigungen,
  Freigabemustern oder Grenzen brauchen die ausdrückliche Freigabe des
  Menschen oder ein Mehrheits-Council-Votum **vor** der Umsetzung.
- **Grenzen (nur diese Pfade):** `.githooks/`, `opencode.jsonc`, `.opencode/`,
  `skills-lock.json`, `AGENTS.md`, `backlog/`. Eine Änderung an diesen
  Grenzen wird nicht ohne Vorab-Freigabe umgesetzt oder gemergt; die fehlende
  Vorab-Freigabe wird als Prozessbefund im Task und in der Retro festgehalten.
- Kein Merge mit ungeklärtem Widerspruch zur Spezifikation, kein Merge mit
  roten Qualitätsschranken, kein direkter Commit auf `main`, kein Push auf
  `main`, kein Force-Push und kein `--no-verify`.
- Nach dem Merge erledigt die zuständige Lane die Aufräumarbeiten: Worktree
  entfernen, `git worktree prune` ausführen, Feature-Branch löschen.

## Pflege-Matrix

| Bereich | Pfade | Bei Änderung mitziehen |
| --- | --- | --- |
| Regeln | `AGENTS.md` | `docs/*.md`, `docs/agents.md`, `docs/index.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `.cursorrules` |
| Rollen/Rechte | `.githooks/`, `opencode.jsonc` | `docs/agents.md`, `docs/workflow.md`, `docs/quality.md` |
| Dokumentation | `docs/` | `docs/index.md`, Anker-Kette, `CHANGELOG.md` |
| Skills | `.agents/skills/` | `skills-lock.json`, `docs/skills-review.md`, `docs/suggested_skills.md` |
| Skripte | `scripts/` | `docs/quality.md`, `CHANGELOG.md` |
| Backlog | `backlog/` | `docs/task-management.md` |
| Betrieb | `podman-compose.yml`, `services/` | `docs/architecture.md`, `docs/security.md`, `docs/observability.md` |

## Schnellbefehle

```bash
# Umgebung prüfen (Exit 0 erwartet)
bash scripts/doctor.sh

# Sync-Stand prüfen (vor neuem Meilenstein: 0 0 erwartet)
git fetch origin && git rev-list --left-right --count origin/main...main

# Hooks installieren (einmalig pro Repository)
bash .githooks/autohook.sh install

# Python-Umgebung synchronisieren (Python 3.12)
uv sync

# Tests und Linter
.venv/bin/pytest tests/unit -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pyright
shellcheck scripts/*.sh scripts/lib/*.sh .githooks/autohook.sh .githooks/hooks/*/*
taplo check pyproject.toml uv.toml
yamllint .
bats tests/unit/pre-commit-main-guard.bats tests/unit/autohook.bats \
  tests/unit/test_doctor_and_hooks.bats tests/unit/test_clean_tmp.bats
bash scripts/check-docs.sh --strict
bash scripts/skills-review-check.sh --strict
```

## Referenzen

- [docs/index.md](docs/index.md) — Dokumentations-Index
- [docs/principles.md](docs/principles.md) — verbindliche Grundprinzipien
- [docs/workflow.md](docs/workflow.md) — Branches, Commits, Worktrees und Workflow
- [docs/quality.md](docs/quality.md) — Hooks und Qualitätssicherung
- [docs/security.md](docs/security.md) — Sicherheitsregeln
- [docs/task-management.md](docs/task-management.md) — Aufgabenverwaltung
- [docs/project-start.md](docs/project-start.md) — Projektstart und Gates
- [docs/testing.md](docs/testing.md) — Teststrategie und Nachweise
- [docs/observability.md](docs/observability.md) — Observability
- [docs/architecture.md](docs/architecture.md) — Architektur und Datenfluss
- [docs/agents.md](docs/agents.md) — Rollen, Schreibhoheit und Agenten-Katalog
- [docs/communication.md](docs/communication.md) — Agent-Bus, Kontext und Übergabe
- [docs/pdr/index.md](docs/pdr/index.md) — Product Decision Records
- [docs/adr/index.md](docs/adr/index.md) — Architecture Decision Records
- [docs/lsp.md](docs/lsp.md) — Language Server und OpenCode-Konfiguration
- [docs/tools.md](docs/tools.md) — Bezugsquellen und projektlokale Beschaffung
- [docs/templates/meilensteine.md](docs/templates/meilensteine.md) — Meilenstein-Baseline
- [docs/templates/review.md](docs/templates/review.md) — Review-Methode
- [docs/SPECS.md](docs/SPECS.md) — Spezifikationsüberblick
- [docs/suggested_skills.md](docs/suggested_skills.md) — installierte Skills und Herkunft
- [docs/skills-review.md](docs/skills-review.md) — Skill-Review-Register
- [CLAUDE.md](CLAUDE.md) — schlanker Einstieg für Claude

---

*Diese Datei enthält die verbindlichen Regeln; Details leben in den verlinkten
Docs und werden bei Bedarf gepflegt.*
