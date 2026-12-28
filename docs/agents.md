# Agenten

[README](../README.md) → [docs/index.md](index.md) → **agents.md**

Zentrale Übersicht der Agenten: Rollen, Rechte, Aufgaben und Einsatz.
Rückverweis: [AGENTS.md](../AGENTS.md)

## 1. Zweck

Diese Datei ist die zentrale Agenten-Übersicht des Projekts. Sie beschreibt
die Rollen und ihre Schreibhoheit, die Grenzen der Rollen sowie den Katalog
der konfigurierten Agenten mit Aufgabe, Einsatz und Rückgabe beziehungsweise
Votum.

Die kanonische Rollen- und Pfadzuordnung steht in
[workflow.md, Abschnitt Schreibhoheit](workflow.md#schreibhoheit). Die Tabelle
in Abschnitt 2 gibt diesen Stand wieder und wird mit ihm synchron gepflegt;
bei Widersprüchen gilt die Tabelle in `workflow.md`.

Bei einer offenen Menschen-Frage kann der Orchestrator das Council befragen;
ein Mehrheits-Votum gilt als Antwort des Menschen. Ablauf und Grenzen stehen
in [AGENTS.md](../AGENTS.md) und im Bus-Mechanismus in
[communication.md](communication.md#council).

## 2. Rollen und Schreibhoheit

Ein Zweig, eine Rolle. Jede Rolle schreibt nur in ihrem Bereich; fremde Dateien
werden per Task angefordert.

| Rolle | Schreibrecht | Agent |
| --- | --- | --- |
| `orchestrator` | `AGENTS.md`, `backlog/` | `orchestrator` |
| `governance` | `docs/`, `README.md`, `CHANGELOG.md`, `.agents/`, `CLAUDE.md`, `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/copilot-instructions.md`, `.github/CODEOWNERS`, `.cursorrules` | `chronicler`, `documenter` |
| `smith` | `services/`, `pyproject.toml`, `uv.lock` | `smith` |
| `prover` | `tests/` | `prover` |
| `judge` | `review/judge/` (nur Vote-Files) | `judge` |
| `warden` | `podman-compose.yml`, `config/`, `scripts/`, `.githooks/`, `.tools/`, `opencode.jsonc`, `.megalinter.yaml`, `.yamllint`, `.markdownlint.yaml`, `.editorconfig`, `.gitignore`, `.dockerignore`, `.containerignore`, `.opencode/`, `Makefile`, `VERSION`, `skills-lock.json`, `.github/workflows/`, `.github/dependabot.yml` | `warden` |
| `backlog` | `backlog/` | `fast-generic` |

Der Orchestrator darf zusätzlich die Bus-Ablage `.bus/**` schreiben; sie bleibt
Laufzeitzustand und wird nicht committet. Der Hook erlaubt für
`Role: orchestrator` `AGENTS.md` und `backlog/`.

Diese Tabelle ist die verbindliche Rollen- und Pfadzuordnung und wird durch den
commit-msg-Hook `.githooks/hooks/commit-msg/060-role-write-scope` technisch
durchgesetzt. Er lehnt einen Commit ab, wenn gestagte Pfade außerhalb der
zugehörigen Schreibhoheit liegen oder der `Role:`-Trailer fehlt.

Die Laufzeit-Sicht der nativen Berechtigungen liegt in `opencode.jsonc` unter
`agents.<id>.permissions` und darf bewusst enger oder breiter sein;
Abweichungen werden in
[workflow.md, Abschnitt Schreibhoheit](workflow.md#schreibhoheit) dokumentiert.

- Der Orchestrator schreibt `AGENTS.md` und — über die `backlog`-CLI —
  `backlog/`; sonst keine Datei. Direkte `edit`-, `write`- und
  `apply_patch`-Zugriffe auf `backlog/` sind gesperrt.
- **Smith und Prover schreiben nicht ineinander.** Der Prover kommt nicht an
  `services/`, der Smith nicht an `tests/`. Das ist die technische Absicherung
  von TDD: Wer implementiert, kann keinen Test abschwächen.
- **Testpfade gehören `prover`.** Die Testpfade dieses Python-Projekts liegen
  unter `tests/` (`tests/unit`, `tests/integration`, `tests/e2e`,
  `tests/robot`). Die Implementierungsrolle schreibt nicht in Testpfade.
- `docs/` gehört `governance`. Weder Smith noch Prover schreiben
  Dokumentation; sie melden den Bedarf als Befund.
- Ein Task über mehrere Bereiche wird zerlegt.
- Vor dem Commit den Diff gegen den eigenen Bereich prüfen.
- Jeder Commit trägt den `Role:`-Trailer; der Hook
  `.githooks/hooks/commit-msg/060-role-write-scope` prüft ihn gegen diese
  Tabelle.
- Es gibt **keine** Pre-Projekt-Ausnahme für Schreibrechte. Vor dem ersten
  Commit gilt dieselbe Tabelle.
- Der Status eines Tasks wird von der Rolle gesetzt, die die Arbeit beendet
  hat; der Orchestrator darf ihn über die Backlog-CLI ebenfalls setzen (z. B.
  nach dem Merge oder für Administrationsaufgaben am Backlog).

## 3. Grenzen der Rollen

Die native Laufzeit-Sicht für `judge`, `orchestrator`, `prover`, `smith` und
`warden` steht in `opencode.jsonc` unter `agents.<id>.permissions`. Sie nutzt
Default-Deny mit gezielten Allows; die Details, Proben und die
Validierungsmatrix stehen in
[workflow.md, Abschnitt Bash als Grenze der Schreibhoheit](workflow.md#bash-als-grenze-der-schreibhoheit).

- Der Orchestrator hat eine eingeschränkte Shell: Erlaubt sind die
  Git-Befehle `git worktree`, `git merge`, `git branch`, `git status`,
  `git log`, `git diff`, `git show`, `git rev-parse` und `git ls-files` sowie
  die Backlog-CLI (`backlog …`, `scripts/backlog.sh …`); für `backlog/` ist
  die CLI der einzige Schreibweg. Dateiänderungen, Commits, Pushes und
  Merge-Aufräumarbeiten delegiert er an die zuständige Lane (Details:
  [workflow.md](workflow.md)).
- Prüfende Rollen wie `judge` und `prover` dürfen lesen und prüfen, aber nicht
  committen; `smith` darf weder stagen noch committen.
- Die Schreibhoheit wird durch die Werkzeuge `edit`/`write` und den
  Commit-Hook durchgesetzt, nicht durch `bash`. Die nativen Permissions sind
  eine zusätzliche Schranke; Details und Restlücken (Interpreter-Einzeiler,
  Projekt-Skripte, Heredocs) stehen in
  [workflow.md](workflow.md#bash-als-grenze-der-schreibhoheit).
- `chronicler` und `documenter` haben seit TASK-50 eigene
  `agents.<id>.permissions`-Blöcke in `opencode.jsonc` (Freigabe des
  Menschen). Für `fast-generic`, `validator`, `paladin`, `skeptic` und die
  weiteren Preset-Agenten sind derzeit keine eigenen Blöcke hinterlegt;
  ihre Commits prüft der Rollen-Hook über den `Role:`-Trailer. Das Nachtragen
  nativer Berechtigungen braucht vorab die Freigabe des Menschen (siehe
  Abschnitt 6).
- Der `orchestrator` darf den Backlog ausschließlich über die CLI pflegen;
  der Wrapper `scripts/backlog.sh` wechselt über `--git-common-dir` in den
  Haupt-Checkout (Git-Wurzel).

**Bekannte Lücke:** Eine Ausgabeumleitung wie `pytest > datei` ist weiterhin
möglich. Sie kann eine Datei erzeugen, die ohne `git add` nicht in den Index
gelangt; wer sie stagt, muss mit dem Hook rechnen, der die gestagten Pfade
gegen die Rolle prüft, und ein unsauberer Arbeitsbaum fällt dem Test-Gate auf.
Die harte Schranke bleibt die Host-Berechtigung.

## 4. Agenten-Katalog

Quellen dieses Katalogs sind die Konfiguration in
`.opencode/oh-my-opencode-slim.json` (Preset `opencode-go`, Top-Level
`agents` und `marketplace.agents_add`), die Gates in
[project-start.md](project-start.md#5-gates), [AGENTS.md](../AGENTS.md) und
[workflow.md](workflow.md). Die pro-Agent-Permissions stehen nicht in dieser
Datei, sondern nativ in `opencode.jsonc` unter `agents.<id>.permissions`.
Vollständige native Permission-Blöcke sind dort derzeit für `judge`,
`orchestrator`, `prover`, `smith`, `warden`, `documenter` und `chronicler`
hinterlegt.

| Agent | Aufgabe | Einsatz | Rückgabe/Votum |
| --- | --- | --- | --- |
| `orchestrator` | Projekt-Leiter: verteilt Aufgaben, routet Befunde, verwaltet Branches und Worktrees, merged nach grünen Gates; pflegt `AGENTS.md` und den Backlog über die CLI | Verteilt und routet, prüft den Status und integriert | Prüft im Backlog, ob alle Gate-Voten vorliegen; transkribiert kein Votum |
| `smith` | Implementiert Produktcode unter `services/` und pflegt `pyproject.toml`/`uv.lock`; macht den roten Test des Provers grün, ohne ihn zu berühren | Produktcode; nicht für Tests, Dokumentation oder Infrastruktur | `PASS`, `FAIL` oder `BLOCKED` mit Arbeitsverzeichnis, Kommandos und Exit-Status, geänderten Dateien; unter 150 Wörtern |
| `prover` | Schreibt Tests unter `tests/` vor der Implementierung und liefert den roten Test mit Fehlernachweis | Tests; nicht für die Implementierung des getesteten Verhaltens | `PASS`, `FAIL` oder `BLOCKED` mit Arbeitsverzeichnis, Kommandos und Exit-Status, geänderten Dateien; unter 150 Wörtern |
| `warden` | Betriebsfläche: Compose, Container-Konfiguration, Datenbank- und Collector-Setup, Skripte, Hooks und Werkzeug-Installation | Nicht für Produktcode, Tests oder Dokumentation | `PASS`, `FAIL` oder `BLOCKED` mit Arbeitsverzeichnis, Kommandos und Exit-Status, geänderten Dateien; unter 150 Wörtern |
| `judge` (Skill) | Prüft, ob alle Abnahmekriterien erfüllt und alle Nachweise vorhanden sind; prüft nicht die Codequalität | Judge-Gate nach dem Test-Gate | Votum selbst im Backlog-Task; schreibt nur sein Vote-File unter `review/judge/` |
| `validator` | Prüft Formatter, Linter und Tests; liefert Befehle, Exit-Codes und Logs. Prüft nicht, ob die Abnahmekriterien erfüllt sind | Test-Gate als erstes Gate | Votum selbst im Backlog-Task; Antwort an den Orchestrator mit höchstens 150 Wörtern |
| `paladin` | Security-Agent; prüft Security und Review-Befunde mit der Review-Methode | Devil bei fertigen Änderungen und Review-Gate | Voten `pass`, `fail`, `fail-mit-Auflagen`; Votum selbst im Backlog-Task |
| `skeptic` | Versucht vor der Umsetzung, den Vorschlag gezielt zu brechen | Devil vor der Umsetzung | Votum selbst im Backlog-Task |
| `chronicler` | Pflegt als Rolle `governance` `CHANGELOG.md`, `README.md`, `SECURITY.md` und `docs/*.md` | Dokumentations-Gate | Votum selbst im Backlog-Task |
| `documenter` | Agent der Rolle `governance`; pflegt mit `chronicler` die Dokumentation | Rolle `governance` | — |
| `fast-generic` | Führt Befehle aus, die der Orchestrator nicht ausführen darf; hat `bash`, aber kein `edit` und kein `write` | Prüfläufe und Befehle, die der Orchestrator nicht ausführen darf; Backlog-Pflege | — |
| `fixer` | Begrenzte mehrdateiige oder mechanische Änderungen | Nicht für Untersuchung, Designentscheidungen, kleine klare Fixes oder kontextreiche Schreibaufgaben | — |
| `explorer` | Nur lesende Erkundung der Codebasis, parallele Suchen, offizielle Dokumentation, aktuelle APIs und knifflige Bugs | Bekannte Dateien direkt lesen und bereits im Kontext vorhandene Fakten direkt nutzen | — |
| `oracle` | Eskalation für große Architektur, Hochrisiko-Abwägungen, Vereinfachung oder Debugging nach zwei fehlgeschlagenen Fixes | Nicht für routinemäßige Verifikation | — |
| `observer` | Analyse von Bildern, PDFs oder Diagrammen, nicht von reinem Text | Vollständigen Dateipfad und Ziel übergeben; erfordert ein vision-fähiges Modell | — |
| `designer` | Gesamte UI/UX: Layout, Hierarchie, Motion, Styling und responsives Verhalten | Nutzerorientierte Texte separat prüfen, ohne die Visuals zu ändern | — |

`chronicler`, `documenter`, `validator`, `paladin`, `skeptic` und
`fast-generic` sind über das Preset beziehungsweise `marketplace.agents_add`
in `.opencode/oh-my-opencode-slim.json` konfiguriert. `chronicler` und
`documenter` haben seit TASK-50 gemäß Freigabe des Menschen auch Einträge
in `opencode.jsonc`.

### Skills je Agent

Die Zuordnung ist die Vereinigung aus dem `skills`-Feld des Presets
`opencode-go` und den Feldern `skills` beziehungsweise `skills_add` in der
Konfiguration `.opencode/oh-my-opencode-slim.json`. Sie sagt, welche Skills ein
Agent laden kann. Welche Skills tatsächlich projektlokal unter
`.agents/skills/` liegen und in `skills-lock.json` gepinnt sind, steht in
[suggested_skills.md](suggested_skills.md).

| Agent | Skills |
| --- | --- |
| `orchestrator` | alle Skills außer `using-superpowers`, `subagent-driven-development`, `executing-plans`, `dispatching-parallel-agents`, `using-git-worktrees`, `finishing-a-development-branch`, `diagnosing-superpowers`; zusätzlich `find-skills` |
| `oracle` | `simplify`, `project-manager-backlog`, `ponytail`, `caveman` |
| `explorer` | `opentelemetry`, `project-manager-backlog`, `ponytail`, `caveman` |
| `designer` | `project-manager-backlog`, `ponytail`, `caveman`, `frontend-craft`, `frontend-design`, `web-design-reviewer`, `modern-javascript-patterns` |
| `fixer` | `simplify`, `systematic-debugging`, `bash-defensive-patterns`, `bats-testing-patterns`, `podman-fedora-rootless`, `opentelemetry`, `playwright-best-practices`, `fastapi-python`, `nodejs-backend-patterns`, `typescript-best-practices`, `vitest`, `project-manager-backlog`, `ponytail`, `caveman` |
| `observer` | `project-manager-backlog`, `ponytail`, `caveman` |
| `paladin` | `project-manager-backlog`, `ponytail`, `caveman`, `ai-agent-security`, `linux-hardening`, `container-hardening`, `container-scanning`, `mcp-server-security`, `secrets-management`, `secret-hygiene`, `k8s-security-policies`, `sql-code-review`, `postgresql-code-review` |
| `documenter` | `project-manager-backlog`, `documentation-writer`, `writing-plans`, `breakdown-epic-pm`, `breakdown-feature-prd`, `create-architectural-decision-record`, `prd`, `architecture-blueprint-generator` |
| `validator` | `podman-fedora-rootless`, `playwright-best-practices`, `bats-testing-patterns`, `vitest`, `project-manager-backlog`, `ponytail`, `caveman` |
| `judge` | `judge`, `project-manager-backlog`, `ponytail`, `caveman` |
| `skeptic` | `project-manager-backlog`, `ponytail`, `caveman`, `step-back`, `code-review-excellence`, `deanchor` |
| `chronicler` | `project-manager-backlog`, `documentation-writer`, `writing-plans`, `breakdown-epic-pm`, `breakdown-feature-prd`, `create-architectural-decision-record`, `prd`, `architecture-blueprint-generator` |
| `fast-generic` | `project-manager-backlog`, `ponytail`, `caveman`, `bash-linux`, `bash-defensive-patterns`, `bash-scripting`, `shellcheck-configuration`, `gh-cli` |
| `smith` | `systematic-debugging`, `simplify`, `verification-planning`, `step-back`, `rust-best-practices`, `python-code-style`, `python-design-patterns`, `python-performance-optimization`, `python-configuration`, `modern-javascript-patterns`, `typescript-advanced-types`, `bash-defensive-patterns`, `shellcheck-configuration`, `frontend-craft`, `api-design-principles`, `project-manager-backlog`, `ponytail`, `caveman` |
| `prover` | `tdd`, `verification-planning`, `deanchor`, `systematic-debugging`, `python-testing-patterns`, `javascript-testing-patterns`, `bats-testing-patterns`, `e2e-testing-patterns`, `webapp-testing`, `playwright-best-practices`, `web-design-reviewer`, `rf-language`, `rf-python-library`, `rf-browser`, `rf-requests`, `rf-setup`, `project-manager-backlog`, `ponytail`, `caveman` |
| `warden` | `podman`, `podman-fedora-rootless`, `container-hardening`, `container-scanning`, `docker-compose`, `linux-hardening`, `linux-administration`, `bash-linux`, `secret-hygiene`, `secrets-management`, `opentelemetry`, `ai-agent-security`, `mcp-server-security`, `k8s-security-policies`, `gh-cli`, `project-manager-backlog`, `ponytail`, `caveman` |

Wer `backlog` oder `scripts/backlog.sh` ausführen darf, hat
`project-manager-backlog`.

## 5. Wann welcher Agent

Vor der Test-Kette steht der Ablauf aus [Grundprinzipien](principles.md):
Spezifikation (oder Spec-Delta) → Vertrag → roter Test → Implementierung. Keine
Implementierungs-Lane startet, bevor die Spezifikation im Task genannt ist.

Die Gate-Kette lautet **Test → Judge → Devil → Review → Dokumentation →
Merge**. Die Gates laufen nacheinander; Judge läuft erst mit dem Test-Votum
als Eingabe, und der Merge erfolgt erst, wenn alle fünf Voten (Test, Judge,
Devil, Review, Dokumentation) vorliegen und grün sind.

| Gate | Agent | Aufgabe im Gate |
| --- | --- | --- |
| Test | `validator` | Formatter, Linter und Tests prüfen; Befehle, Exit-Codes und Logs liefern |
| Judge | Skill `judge` | Abnahmekriterien, Nachweise und Spec-Verweis prüfen |
| Devil | `skeptic` vor der Umsetzung; `paladin` bei fertigen Änderungen | Vorschlag beziehungsweise fertige Änderung gezielt brechen; ist `skeptic` nicht verfügbar, übernimmt der Orchestrator die Gegenposition und vermerkt das im Votum |
| Review | `paladin` plus Review-Methode aus [docs/templates/review.md](templates/review.md) | Security und Review-Befunde prüfen |
| Dokumentation | `chronicler` | `CHANGELOG.md`, `README.md` und `docs/*.md` aktualisieren |
| Merge | `orchestrator` | Merged nur, wenn alle Gates grün sind |

Darüber hinaus gelten die Einsatzregeln aus den Agenten-Konfigurationen:

- `smith` implementiert Produktcode erst, wenn die Spezifikation (oder das
  Spec-Delta) im Task genannt ist, und macht den roten Test des Provers grün,
  ohne Tests, Dokumentation oder Infrastruktur zu schreiben.
- `prover` schreibt zuerst den roten Test unter `tests/` und liefert ihn mit
  Fehlernachweis, bevor die Implementierung existiert.
- `warden` ist für die Betriebsfläche zuständig, nicht für Produktcode,
  Tests oder Dokumentation.
- `fast-generic` führt aus, was der Orchestrator nicht ausführen darf, und
  kann selbst keine Datei schreiben.

## 6. Pflege

- Ein Thema pro Datei: Diese Datei bleibt die zentrale Agenten-Übersicht;
  die kanonische Rollen-Tabelle wird in
  [workflow.md](workflow.md#schreibhoheit) gepflegt und hier gespiegelt.
- Jede Erweiterung der Rollen- oder Schreibhoheit braucht die Freigabe des
  Menschen oder ein Mehrheits-Council-Votum **vor** der Umsetzung (siehe
  [AGENTS.md](../AGENTS.md)). Das gilt insbesondere für Änderungen an
  `agents.<id>.permissions` in `opencode.jsonc` sowie für neue Rollen oder
  Pfadrechte. Erst danach folgt die Reihenfolge Tabelle → Hook →
  Host-Berechtigungen. Eine nachträgliche Freigabe heilt die fehlende
  Vorab-Freigabe nicht; die fehlende Vorab-Freigabe wird als Prozessbefund im
  Task und in der Retro festgehalten.
- Ändert sich die Schreibhoheit einer Rolle, wird zuerst die Tabelle in
  [workflow.md, Abschnitt Schreibhoheit](workflow.md#schreibhoheit) angepasst
  und danach der Hook `.githooks/hooks/commit-msg/060-role-write-scope` sowie
  die Laufzeit-Berechtigungen in `opencode.jsonc`.
- Neue Dokumente werden in [docs/index.md](index.md) eingetragen und in die
  Anker-Kette aufgenommen.
