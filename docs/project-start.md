# Projektstart

[README](../README.md) → [docs/index.md](index.md) → **project-start.md**

Was ab dem Startschuss gilt. Pre-Projekt-Regeln: [workflow.md](workflow.md).
Rückverweis: [AGENTS.md](../AGENTS.md)

> Hinweis zum Projektstand: Dieses Projekt ist bereits gestartet und
> abgenommen (Milestone 1 `v0.1.0` und Auth-Meilenstein, Stand 2026-12-18;
> siehe [README](../README.md) und [abnahme.md](abnahme.md)). Die folgenden
> Abschnitte beschreiben den Startprozess als Referenz und für neue Klone.

## 1. Startschuss

Projektstart ist erreicht, wenn:

- `backlog init` ausgeführt ist,
- die Statuswerte aus
  [task-management.md](task-management.md#status) in
  `backlog/config.yml` eingetragen sind,
- Meilenstein `M1` definiert ist,
- die Task-Pflicht aktiv ist,
- die Klärungsfragen beantwortet sind.

### Klärung vor dem Startschuss

**Grundsatz:** Der Orchestrator trifft keine Annahmen über Werkzeuge,
Versionen, Versionsmanager, Frameworks, Paketmanager, Teststrategie,
Schnittstellen oder Zielumgebung. Kann er eine Entscheidung nicht aus der
Projektbeschreibung belegen, fragt er. Viele Rückfragen sind erwünscht, nicht
lästig.

**Fehlende Werkzeuge:** Fehlt ein Werkzeug, meldet der Orchestrator das und
fragt. Er installiert es nicht, ersetzt es nicht und unterstellt keine
Version.

**Fragekatalog:** Vor dem Start klärt der Orchestrator:

- Runtime und Version,
- Versionsmanager (`nvm`, `volta`, `fnm`, `asdf`, `uv`, `rustup`) und ob er
  vorhanden ist,
- Paketmanager,
- Testframework und Testarten,
- Web-UI und Frontend-Stack,
- Datenbank und Migrationen,
- Schnittstellen und Protokolle,
- Deployment, Container und Zielumgebung,
- Namens- und Sprachkonventionen, darunter zwei Pflichtfragen:
  - **Sprache der Projekt-Dokumentation:** alles Schriftliche im Projekt
    (Docs, README, CHANGELOG, Backlog-Tasks, Code-Kommentare soweit
    verlangt). Default ist Deutsch gemäß `AGENTS.md` Abschnitt 4; eine
    andere Wahl ist möglich und wird begründet.
  - **Sprache des Chat-Interfaces:** die Sprache, in der der Agent dem
    Menschen antwortet. Default ist Deutsch; eine andere Wahl ist möglich
    und wird begründet.
- Language Server (LSP): welche Sprachen und Server das Projekt braucht, ob
  sie vorhanden sind und wie sie projektlokal beschafft werden (siehe
  [docs/lsp.md](lsp.md), keine globalen Installationen),
- MCP-Integrationen: welche MCP-Server und Werkzeuge die Entwicklung nutzt,
  wie sie konfiguriert werden (Projektkonfiguration wie `opencode.jsonc`
  bzw. die Agentenkonfiguration) und welche Berechtigungen sie erhalten,
- GitHub-Anbindung: `gh` ist installiert und angemeldet,
- Repository-Sichtbarkeit auf GitHub: öffentlich oder privat,
- Testpfade der Sprache: welche Verzeichnisse Tests enthalten (z. B.
  `src/test` bei Java, `__tests__` bei JS/TS, `tests/` bei Rust/Python; in
  diesem Projekt `tests/unit`, `tests/integration`, `tests/e2e` und
  `tests/robot`); danach werden die Sperren in Rollen-Hook und
  Host-Konfiguration angepasst,
- installierte Skills und ihr Review-Status (`docs/skills-review.md`; das
  Review-Register wird mit TASK-50 nachgezogen),
- Zuordnung der Skills zu Rollen: jede Rolle braucht mindestens einen
  projekt-sprachspezifischen Skill; Stack-spezifische Skills sind
  installiert, aber nicht standardmäßig zugeordnet; die Kandidaten
  für den Projektstart sind: `rf-language`, `rf-setup`, `rf-browser`,
  `rf-requests`, `rf-restinstance`, `rf-python-library` (Robot Framework),
  `playwright-best-practices`, `e2e-testing-patterns`, `webapp-testing`,
  `javascript-testing-patterns`, `breakdown-test`,
  `structured-autonomy-generate`, `structured-autonomy-implement`,
  `git-guardrails-claude-code`, `docker-compose`, `linux-administration`,
  `secrets-management`, `k8s-security-policies`, `sql-code-review`,
  `ci-cd-security`. Für dieses Projekt sind die Python-/Podman-/Test-Skills
  in `skills-lock.json` und
  [suggested_skills.md](suggested_skills.md) dokumentiert; die Zuordnung
  vollständiger Stack-Skills steht noch aus (TASK-50).
- bevorzugt Best-Practices-, Review- und Dokumentations-Skills der jeweiligen
  Programmiersprache und des Frameworks; Maßstab für Dokumentations-Skills
  ist die [Doku-Best-Practices](best-practices-code-dokumentation.md),
- Abnahmekriterien und Definition of Done.

Die Prüfung der Skills ist Pflicht, nicht Kür: Ein Skill ohne Review-Eintrag
wird nicht genutzt, und eine Rolle ohne projekt-sprachspezifischen Skill bleibt
bis zur Klärung unbesetzt.

**Ablauf:** Fragen werden in zusammengefassten Blöcken gestellt, nicht einzeln.
Die Antwort des Menschen ist verbindlich. Antworten werden an den vorhandenen
Stellen festgehalten: in der Technologietabelle von
[docs/PROJECT.md](PROJECT.md), als Annahmen in Abschnitt 8 von
[docs/SPECS.md](SPECS.md) und bei Entscheidungen mit Alternativen als ADR unter
`docs/adr/`. Versionen gehören in die Abhängigkeitsdatei des Projekts
(`requires-python` in `pyproject.toml`, `uv.lock`), nicht in
[docs/tools.md](tools.md), das bewusst versionsfrei bleibt.

**Blockade:** Eine offene Frage blockiert den Start. „Vorläufig“ zu entscheiden
ist nicht erlaubt. Nur eine ausdrückliche Anweisung des Menschen, selbst zu
entscheiden, ist eine Ausnahme; die Entscheidung wird dann mit Begründung als
ADR festgehalten.

**Selbsttest:** Kann der Orchestrator nicht auf die Stelle in der
Projektbeschreibung verweisen, die eine Frage beantwortet, fragt er.

**Verdachtsmoment:** Ein Projektstart ohne eine einzige Rückfrage ist
verdächtig, sofern die Beschreibung nicht nachweislich vollständig ist.

Details: [Grundprinzipien](principles.md) und [AGENTS.md](../AGENTS.md).

Bis dahin gelten die Pre-Projekt-Regeln: Branch und Worktree nach
`feature/TASK-<nr>-<slug>`, kein Meilenstein, keine Task-ID.

### GitHub-Repoeinstellungen

Am GitHub-Repository eines neuen Projekts werden beim Start gesetzt:

- **Branch Protection für `main`:** nur Pull Requests, kein Force-Push,
  keine direkten Pushes, „Require conversation resolution before merging"
  aktiv. Required Status Checks erst, wenn die CI-Workflows existieren (M9).
- **`delete_branch_on_merge = true`:** Branch nach dem Merge löschen.
- **Wiki deaktiviert.**
- **Repo-Beschreibung und Topics gesetzt.**

**Hinweis:** Bei privaten Repositories ist Branch Protection nur mit
GitHub Pro verfügbar. Ohne Pro (und solange das Repo privat ist) bleibt sie
aus und `main` ist technisch pushbar.

**Hinweis:** Code Scanning (CodeQL) und Secret Scanning sind in öffentlichen
Repositories kostenlos; private Repositories benötigen dafür GitHub Advanced
Security. Ist Code Scanning nicht aktiviert, schlägt der CodeQL-Workflow beim
Hochladen fehl. Vor Projektstart klären, ob das Repository öffentlich ist oder
GitHub Advanced Security bereitsteht.

### Prüfpunkte und Marker

In diesem Projekt existiert derzeit kein Hook `070-project-start` und keine
Bibliothek `scripts/lib/project-start-checks.sh`; die Template-Prüfpunkte und
Marker unter `docs/projekt-start/` sind noch nicht übernommen (TASK-49 prüft
die Angleichung). Aktuell prüft `scripts/doctor.sh` die Projektbasis:
Git-Wurzel, Python-3.12-`.venv`, Kernabhängigkeiten, Projektkonfiguration,
installierte Hooks, `backlog/` und die Verfügbarkeit der Werkzeuge.

**Notbremse:** Die Template-Umgebungsvariable `PROJECT_START_CHECK=off` ist in
diesem Projekt nicht implementiert.

## 2. Meilensteine

Meilensteine verwenden `M<Zahl>` und bei Bedarf `M<Zahl>.<Zahl>` (zum Beispiel
`M1` und `M1.1`). Ihre Statuswerte sind `geplant`, `aktiv`, `abgeschlossen`
und `abgebrochen`. Die Reihenfolge der Meilensteine regelt
[task-management.md](task-management.md).

Die orientierende Meilenstein-Struktur (`M-1` über `M0`–`M9` bis `Mx`) steht in
der Vorlage [templates/meilensteine.md](templates/meilensteine.md). Sie ist die
Baseline; Abweichungen nur ausdrücklich.

Jeder Meilenstein wird im Backlog angelegt; eine Meilenstein-Tabelle in
[docs/PROJECT.md](PROJECT.md) wird bei Bedarf mitgeführt (der aktuelle Stand
enthält dort keine Tabelle). Ab Projektstart gehört jeder Branch und Worktree
genau zu einem Task und folgt dem Branch-Muster aus [workflow.md](workflow.md).

Ein Meilenstein ist abgeschlossen, wenn alle zugeordneten Epics, Stories und
Tasks `Done` sind (nicht nur die Tasks), Gate-Nachweise verlinkt, seine
Metriken erfasst und eine Retro durchgeführt sind. Abgeschlossene und
abgebrochene Meilensteine bleiben mit ihrem Status in der Tabelle; ihre Tasks
wandern ins Backlog-Archiv. Abschluss und Planungsstart des nächsten
Meilensteins werden nachweislich abgehakt, nicht nur besprochen; die Regeln
stehen in [task-management.md](task-management.md) und im Planning-Gate.

Bevor ein Meilenstein auf `aktiv` gesetzt wird, wird das Planning-Gate
durchlaufen: jede Story hat mindestens einen Task, jeder Task ist
DoR-konform mit Assignee, der Abhängigkeitsgraph ist azyklisch und die
Exit-Kriterien sind formuliert. Details: [task-management.md](task-management.md).

### M1: Walking Skeleton

- Dünner End-to-End-Schnitt durch alle geplanten Komponenten.
- Lokal startbar, mit mindestens einem durchgehenden Abnahmetest.
- Erst danach Breite und Tiefe ausbauen.
- Ein Meilenstein M1 ohne lauffähigen Durchstich ist keine Stufe, sondern eine
  Sammlung von Teilen.

## 3. Spikes

- Zeitboxed, Erkenntnisziel statt Lieferziel.
- Ergebnis: Decision plus Kurzbericht.
- Spike-Code wird nicht gemerged; er wird verworfen oder neu geschrieben.
- Ein Spike ohne Antwort auf die Ausgangsfrage ist ein verlorener Task.
- Für Task-Status und Abbruchkriterien siehe
  [Task-Management](task-management.md#status) und die
  [Spike-Vorlage](templates/spike.md).

## 4. Decisions und Spec-Delta

Jede Entscheidung mit Alternativen wird festgehalten: Kontext, Optionen,
gewählte Option, Begründung, Konsequenzen, Datum, Autor. Ablage: ADR unter
`docs/adr/` nach der [verbindlichen ADR-Vorlage](adr/index.md).

Ändert eine Entscheidung die Spezifikation, gehört ein Delta dazu:

- vorher (wortgleich),
- nachher (vollständig),
- Grund,
- Auswirkungen auf Verträge und Tests.

Eine stille Neufassung ist Drift und ein Befund.

## 5. Gates

Reihenfolge: **Test → Judge → Devil → Review → Dokumentation → Merge.**

Vor der Gate-Kette steht **Spec vor Code**: Die Spezifikation (oder das
Spec-Delta) liegt vor der ersten Code-Zeile vor und ist im Task genannt.
Implementierung ohne Spezifikation gilt als Prozessbefund und wird nicht
geprüft.

- **Test — Validator-Agent:** prüft Formatter, Linter und Tests und liefert
  Befehle, Exit-Codes und Logs. Prüft nicht, ob die Abnahmekriterien erfüllt
  sind.
- **Judge — Skill `judge` (`.agents/skills/judge/`):** prüft, ob alle
  Abnahmekriterien erfüllt und alle Nachweise vorhanden sind. Zusätzlich prüft
  er, dass die Spezifikation beziehungsweise das Spec-Delta im Task genannt
  und aktuell ist. Zusätzlich prüft er die Status-Historie des Tasks:
  mindestens `In Progress` wurde gesetzt, und kein `Done` ohne Merge.
  Zusätzlich prüft er den Arbeitsumfang: Die Änderungen betreffen nur den
  beschriebenen Task, nichts aus einem späteren Task oder Meilenstein ist
  vorgezogen (siehe [Task-Management](task-management.md)).
  Prüft nicht die Codequalität.
- **Devil:** vor der Umsetzung versucht der Agent `skeptic` (falls im Host
  installiert), den Vorschlag gezielt zu brechen; bei fertigen Änderungen
  übernimmt das der Security-Agent `paladin`. Ist `skeptic` nicht verfügbar,
  übernimmt der Orchestrator die Gegenposition und vermerkt das im Votum.
- **Review — `paladin` plus Review-Methode aus
  [docs/templates/review.md](templates/review.md):** prüft Security und
  Review-Befunde. Mögliche Voten: `pass`, `fail`,
  `fail-mit-Auflagen`.
- **Dokumentation — `chronicler`:** aktualisiert `CHANGELOG.md`,
  `README.md`, `SECURITY.md` und `docs/*.md`.
- **Merge — Orchestrator:** merged nur, wenn alle Gates grün sind. Vor dem
  Merge prüft er mit `backlog task view <task-id>`, dass der Task nicht mehr
  auf `To Do` oder `Blocked` steht.

Jeder prüfende Agent schreibt sein Votum **selbst in den Backlog-Task**:

```bash
backlog task edit <task-id> \
  --comment "Test: pass. Elf Prüfungen exit 0, 105 Tests. Nachweis:
docs/nachweise/<task-id>.md" \
  --comment-author validator
```

Der Orchestrator transkribiert kein Votum. Er prüft mit
`backlog task view <task-id>`, ob alle fünf Voten (Test, Judge, Devil,
Review, Dokumentation) vorliegen, und routet.
Lange Nachweise liegen als Datei unter `docs/nachweise/<task-id>.md` und
werden aus dem Task verlinkt.

- `fail` ohne benennbaren Mangel ist ungültig.
- **Der Orchestrator baut nicht und prüft nicht.** Er hat kein Schreibrecht
  auf Code oder Doku; siehe [AGENTS.md](../AGENTS.md).
  Ein Befund geht an den Subagenten zurück, der die Datei geschrieben hat.
- Maximal drei Durchläufe pro Task und Gate, danach `Blocked`.
- Derselbe Fehler in zwei Tasks: Pflicht-Retro.

### Rueckgabevertrag fuer pruefende Agenten

Ein pruefender Agent schreibt sein Votum in den Backlog-Task und antwortet
dem Orchestrator mit **hoechstens 150 Woertern**:

- dem Votum,
- je offener Auflage eine Zeile mit `Datei:Zeile`,
- dem Pfad der Nachweisdatei, falls er eine angelegt hat.

Die Begruendung gehoert in den Task-Kommentar, nicht in die Antwort. Ein
Bericht von 1500 Woertern kostet den Orchestrator Kontext, ohne eine
Entscheidung zu ermöglichen. Der Orchestrator liest ihn nicht.

Ein Agent, der diese Grenze nicht einhaelt, ist ein Befund gegen den Auftrag,
nicht gegen die gepruefte Aenderung.

### Wellen-Gates

Bei parallelen Subagenten derselben Welle darf eine gemeinsame Gate-Kette statt
einer Kette je Task laufen, wenn alle beteiligten Tasks dieselbe Basis, dieselbe
Toolchain und disjunkte Schreibbereiche teilen.

Der Orchestrator muss das im Task-Kommentar begruenden. Ohne Begruendung gilt
die Kette je Task.

### Reihenfolge der Gates einhalten

Die Gates laufen **nacheinander**, nicht parallel. Judge prüft, ob die
Abnahmekriterien erfüllt **und die Nachweise vorhanden** sind. Startet Judge,
bevor das Test-Gate sein Votum abgelegt hat, findet es die Nachweise nicht
und muss `fail` vergeben — obwohl die Sache inhaltlich in Ordnung ist. Das
ist ein Prozessfehler und kein Mangel der Änderung.

Verbindliche Reihenfolge:

1. **Test** ausführen und das Votum ablegen.
2. **Judge** mit dem Test-Votum als Eingabe ausführen.
3. **Devil** und **Review** ausführen.
4. **Dokumentation** ausführen.
5. **Merge** erst, wenn alle fünf Voten (Test, Judge, Devil, Review,
    Dokumentation) vorliegen und grün sind.

Devil und Review dürfen parallel zu Schritt 1 und 2 laufen, weil sie den Code
und nicht die Testnachweise prüfen. Judge darf das nicht. Die Dokumentation
läuft als letztes Gate vor dem Merge.

### Prüfer ohne Schreibberechtigung

Ein lesender Prüfer kann eine Datei nicht anlegen. Er kann aber die
`backlog`-CLI aufrufen — das ist ein normales Werkzeug und kein
Schreibzugriff auf eine Datei, die ihm verwehrt wäre.

Verbindliches Vorgehen:

- Der Prüfer schreibt sein Votum selbst mit
  `backlog task edit <task-id> --comment ... --comment-author <agent>`.
- Die Transkription durch den Orchestrator ist **unzulässig**. Sie bläht den
  Orchestrator-Kontext auf und verletzt [AGENTS.md](../AGENTS.md).
- Hat ein Prüfer wirklich kein CLI-Werkzeug, wird er nicht als Prüfer
  eingesetzt, sondern ein schreibender Agent wendet die Prüfmethode an. Der
  Judge-Skill ist dafür das Vorbild.
- Der Orchestrator nimmt in keinem Fall ein Votum als Text entgegen.

### Formatregeln für Voten

Ein Votum ist eine versionierte Markdown-Datei und unterliegt denselben
Prüfungen wie jede andere Datei. `.editorconfig` setzt für Markdown
`indent_size = 2`; Fortsetzungszeilen unter einer nummerierten Liste werden
deshalb mit **vier** Leerzeichen eingerückt, nicht mit drei oder fünf.

Ein EditorConfig-Checker und das Template-Skript `scripts/normalize-markdown.sh`
sind in diesem Projekt derzeit nicht eingebunden (TASK-49 prüft die
Übernahme). Voten stehen im Backlog-Task und werden von der CLI erzeugt; sie
unterliegen dieser Prüfung nicht.

Grundlagen für die Gates: [Testing](testing.md) und
[Observability](observability.md).

## 6. Task-Abschluss und Nachweise

Die verbindliche allgemeine Definition of Done steht in
[AGENTS.md](../AGENTS.md). Dieser Abschnitt beschreibt die taskbezogenen
Gate-Nachweise und ersetzt oder dupliziert sie nicht.

Für den Task-Gate-Nachweis vor dem Merge (Testnachweise im Detail:
[testing.md](testing.md)):

1. Abnahmekriterien erfüllt und belegt.
2. Roter Test dokumentiert, der ohne die Änderung fehlschlägt.
3. Formatter, Linter, Tests grün.
4. Review `pass`, kein offenes Veto, kein offener Security-Befund „hoch“.
5. Doku im selben Task aktualisiert.
6. Keine neuen `TODO`-Kommentare ohne Task.

Nach dem Merge:

1. Der Merge-Commit folgt dem Projekt-Workflow (`git merge --no-ff` auf
   `main` mit den Trailern `Role:` und `Task:`, siehe
   [workflow.md](workflow.md#merge-gate)).
2. Verifikation auf dem Merge-Ergebnis ist grün.
3. Nachweise im Task verlinkt.
4. Die Lane (oder `fast-generic`) setzt den Task auf `Done` mit einem
   Abschluss-Kommentar: PR-Nummer, Merge-Commit und Nachweis-Pfad. Der
   Orchestrator merged und darf den Statuswechsel über die Backlog-CLI
   selbst ausführen.

## 7. Metriken

Pro Meilenstein: Zykluszeit pro Task (Median), Anteil Nacharbeit, Gate-Fehlerquote,
blockierte Zeit, Token pro Start (Bytes / 4), rote Vorfälle.

Ohne Zahlen ist die Retro ein Gespräch, keine Verbesserung.

## 8. Startprobe

```bash
scripts/doctor.sh
```

Prüft Git-Wurzel, die Python-3.12-Umgebung (`.venv` und Kernabhängigkeiten),
die Projektkonfiguration (`pyproject.toml`, `uv.lock`, `uv.toml`,
`.gitignore`, `.editorconfig`, `config/env-template`), die installierten Hooks
und die Verfügbarkeit von `shellcheck`, `ruff`, `pyright`, `taplo`,
`yamllint`, `bats`, `podman` und `podman-compose`. Fehlende Hooks oder ein
fehlendes `backlog/` führen zu Exit `1`; fehlende Werkzeuge werden als Warnung
gemeldet. Exit `1` gibt es nur bei echten Fehlern.
