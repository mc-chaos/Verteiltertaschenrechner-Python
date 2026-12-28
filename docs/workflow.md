# Git-Workflow

## Grundmodell

Der Haupt-Checkout bleibt auf `main`. Jede Aufgabe wird in einem isolierten
Worktree unter `worktrees/<slug>/` auf einem eigenen Feature-Branch bearbeitet.
Das Projekt wird zusätzlich als öffentliches GitHub-Repository unter
`https://github.com/mc-chaos/Verteiltertaschenrechner-Python` veröffentlicht;
die Integration erfolgt über Branch und Pull Request oder lokal per Merge.

```bash
# Worktree anlegen (Beispiel)
git worktree add worktrees/task-02-shared-core -b feature/TASK-02-shared-core
```

- `main` ist geschützt. Direkte Pushes auf `refs/heads/main` blockieren die
  GitHub-Branch-Protection und `.githooks/hooks/pre-push/010-prevent-main-push`.
  Direkte Commits auf lokalen `main` lehnt
  `.githooks/hooks/pre-commit/090-main-commit-guard` ab; Merge-Commits aus
  `git merge` (mit `MERGE_HEAD`) bleiben erlaubt.
- Push ist Teil des normalen Workflows; eine gesonderte Freigabe des Menschen
  ist nicht erforderlich. Änderungen gehen trotzdem immer über einen Branch
  und einen Pull Request gegen `main`.
- Feature-Branches folgen dem Muster `feature/TASK-<nr>-<slug>`, PR-Zweige
  `release/<name>`.
- Backlog-Änderungen erfolgen ausschließlich im Haupt-Checkout auf dem
  täglichen Branch `backlog/<JJJJ-MM-TT>` (mit `Role: backlog`) über die
  `backlog`-CLI; `scripts/backlog.sh` löst dafür den Haupt-Checkout über
  `--git-common-dir` auf. Der Hook `080-backlog-worktree` verhindert
  Backlog-Commits aus verknüpften Worktrees.
- `worktrees/` ist git-ignoriert und bleibt unter der Git-Wurzel.

## Synchronisation mit origin/main

Der lokale `main` wird regelmäßig mit `origin/main` synchronisiert – spätestens
zum Abschluss eines Epics oder Meilensteins.

Pflicht-Prüfpunkt vor dem Start eines neuen Meilensteins:

```bash
git fetch origin
git rev-list --left-right --count origin/main...main
```

Die Ausgabe muss `0	0` liefern (zwei durch Tab getrennte Nullen). Andernfalls
zuerst die ausstehenden lokalen Commits über einen Branch (`release/<name>`) und
einen Pull Request nach `origin/main` bringen, den PR nach grünen Checks mergen
und lokal `git pull --ff-only origin main` ausführen, bevor neue Arbeit beginnt.

## Veröffentlichen (öffentliches GitHub-Remote)

Das öffentliche Remote ist das Ziel des normalen Branch-und-PR-Workflows. Für
`origin/main` gilt [ADR-008](adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md):
Der Pull-Request-Weg ist der Regelweg. ADR-008 wird nicht umgeschrieben (ADRs
sind unveränderlich).

- Einmalig in der Git-Wurzel das Remote anlegen:

  ```bash
  git remote add origin https://github.com/mc-chaos/Verteiltertaschenrechner-Python.git
  ```

- Direkte Pushes auf `main` sind verboten (GitHub-Branch-Protection und
  `.githooks/hooks/pre-push/010-prevent-main-push`); es gibt keine
  `--no-verify`-Ausnahme mehr.

- Regelweg per Pull Request (Push ist Teil des normalen Workflows):

  ```bash
  git switch -c release/<name> main
  git push -u origin release/<name>
  gh pr create --base main --head release/<name> --title "<titel>" --body-file tmp/<body>.md
  gh pr merge <nr> --merge --delete-branch
  git switch main && git pull --ff-only origin main
  git branch -d release/<name>  # falls lokal noch vorhanden
  ```

- Veröffentlicht wird ausschließlich der Stand von `main`. Tags
  (`milestone-1`, `milestone-2`, `v0.1.0`) und weitere Branches bleiben lokal;
  ein für den PR gepushter `release/<name>`-Branch ist nur ein temporärer
  PR-Zweig und wird nach dem Merge gelöscht.
- Das Repository ist öffentlich: Nichts Vertrauliches committen;
  `config/local-secrets.conf` bleibt ignoriert.

## Python-Umgebung in Worktrees

Das kanonische `.venv` liegt im Haupt-Checkout. Worktrees erzeugen einen relativen
Symlink, damit `.venv/bin/...` direkt funktioniert:

```bash
ln -s ../../.venv .venv
```

Falls ein Worktree keinen Symlink besitzt, fallen `scripts/doctor.sh` und der
`pre-commit`-Hook automatisch auf `<Haupt-Checkout>/.venv` zurück. Der
Haupt-Checkout wird über `git rev-parse --git-common-dir` ermittelt. Der Symlink
bleibt die empfohlene Variante, weil Werkzeuge und IDE dann unverändert
`.venv/bin/...` auflösen.

## Merge-Gate

Ein Feature wird erst nach folgenden Bedingungen integriert:

1. Alle Tests und Qualitätsschranken sind grün.
2. Review ist abgeschlossen.
3. Die Integration erfolgt lokal mit `git merge --no-ff` auf `main` oder über
   einen gemergten Pull Request gegen `main`; die Task-Historie bleibt über den
   Merge-Commit sichtbar. Direkte Commits auf `main` lehnt
   `.githooks/hooks/pre-commit/090-main-commit-guard` ab; Merge-Commits aus
   `git merge` bleiben zulässig.

```bash
git switch main
git merge --no-ff feature/TASK-02-shared-core \
  -m "chore(merge): integrate TASK-02 shared core" \
  -m "Role: <rolle>" \
  -m "Task: TASK-02"
```

Merge-Commits tragen laut `AGENTS.md` `Role:`- und `Task:`-Trailer. Der
`060-role-write-scope`-Hook nimmt Merge-Commits von der Rollen- und Pfadprüfung
aus, verlangt sie also nicht technisch; die Konvention bleibt verbindlich.
Bricht ein Hook den Merge-Commit ab, wird der Merge mit `git commit` samt
Trailern nachgezogen statt erneut zu mergen.

## Aufräumen nach dem Merge

Nach dem Merge wird der Worktree entfernt und der Branch gelöscht. Zwischen
beiden Schritten steht `git worktree prune`: Ein entferntes
Worktree-Verzeichnis bleibt sonst als prunable Eintrag in der
Git-Administration, und `git branch -d` verweigert dann das Löschen des
Branches.

```bash
git worktree remove worktrees/task-02-shared-core
# prunable Einträge entfernen, bevor der Branch gelöscht wird
git worktree prune
git branch -d feature/TASK-02-shared-core
```

Ein Worktree mit nicht versionierten Änderungen wird nicht mit `--force`
entfernt; erst sichern, dann entfernen.

## Commits

Es gelten Conventional Commits:

```text
<typ>(<scope>)?: <beschreibung>
```

Erlaubte Typen: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `ci`, `bump`.

Der `commit-msg`-Hook prüft den Header. Merge-Commits (`^Merge `) und vom
`backlog`-CLI erzeugte Nachrichten (`^backlog:`) sind ausgenommen. Eigene
Änderungen werden mit einem passenden Typ committet, z. B.
`chore(repo): ...`.

## Versionierung

- Semantic Versioning: `MAJOR.MINOR.PATCH`.
- Neue Funktionen erhöhen `MINOR`, Fehlerbehebungen `PATCH`, inkompatible
  Änderungen `MAJOR`.
- `CHANGELOG.md` folgt Keep a Changelog und wird pro Task aktualisiert.

## Hooks installieren

Die Hooks liegen versioniert unter `.githooks/` und werden in das gemeinsame
Git-Hook-Verzeichnis installiert. Dadurch greifen sie in Haupt-Checkout und
Worktrees identisch.

```bash
bash .githooks/autohook.sh install
```

Details und Prüfungen: [`quality.md`](quality.md).

## Schreibhoheit

Die folgende Tabelle ist für dieses Projekt verbindlich und die kanonische
Rollen-Tabelle: Der Commit-Hook
`.githooks/hooks/commit-msg/060-role-write-scope` setzt sie technisch durch. Die
Laufzeit-Sicht liegt in `opencode.jsonc` unter
`agents.<id>.permissions` und darf bewusst enger oder breiter sein; Abweichungen
werden in diesem Abschnitt dokumentiert.

| Rolle | Schreibrecht | Agent |
| --- | --- | --- |
| `orchestrator` | `AGENTS.md`, `backlog/` | `orchestrator` |
| `governance` | `docs/`, `README.md`, `CHANGELOG.md`, `.agents/`, `CLAUDE.md`, `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/copilot-instructions.md`, `.github/CODEOWNERS`, `.cursorrules` | `chronicler`, `documenter` |
| `smith` | `services/`, `pyproject.toml`, `uv.lock` | `smith` |
| `prover` | `tests/` | `prover` |
| `judge` | `review/judge/` (nur Vote-Files) | `judge` |
| `warden` | `podman-compose.yml`, `config/`, `scripts/`, `.githooks/`, `.tools/`, `opencode.jsonc`, `.megalinter.yaml`, `.yamllint`, `.markdownlint.yaml`, `.editorconfig`, `.gitignore`, `.dockerignore`, `.containerignore`, `.opencode/`, `Makefile`, `VERSION`, `skills-lock.json`, `.github/workflows/`, `.github/dependabot.yml` | `warden` |
| `backlog` | `backlog/` | `fast-generic` |

- Jeder Commit trägt einen `Role:`-Trailer; der Hook
  `.githooks/hooks/commit-msg/060-role-write-scope` prüft ihn.
- Der `orchestrator` darf die im Abschnitt „Bash als Grenze der Schreibhoheit“
  dokumentierten Git-Befehle und die Backlog-CLI (`backlog …`,
  `scripts/backlog.sh …`) ausführen und den Backlog ausschließlich über die
  CLI pflegen. Direkte `edit`-/`write`-/`apply_patch`-Zugriffe auf `backlog/`
  sind gesperrt.
  `backlog/` in Tabelle und Hook bezeichnet die Commit-Pfadmenge für diese
  CLI-Änderungen; sie umfasst für den `orchestrator` `AGENTS.md` und `backlog/`.
- Für Backlog-Aufrufe außerhalb des Haupt-Checkouts und aus der
  Orchestrator-Sitzung ist `scripts/backlog.sh` Pflicht. Der Wrapper wechselt
  in den Haupt-Checkout (Git-Wurzel) über `--git-common-dir`, bevor er die
  Backlog-CLI aufruft; `080-backlog-worktree` verhindert Backlog-Commits aus
  verknüpften Worktrees.
- Tabelle und Commit-Hook nennen dieselbe Pfadmenge: Für den `orchestrator`
  führen beide `AGENTS.md` und `backlog/`; die Tabelle ist die Quelle der
  Wahrheit, der Hook setzt sie durch.
- Die Beispiel-Vorlage der Umgebungsdatei ist derzeit nicht im Repository
  versioniert (versioniert ist `config/env-template` unter `config/`); deshalb
  führt der Hook sie nicht. Die Laufzeit-Berechtigungen in
  `opencode.jsonc` (`agents.warden.permissions`) erlauben dem `warden` weiterhin
  jede `*.example`-Datei; bei künftiger Versionierung wird der Eintrag in
  Tabelle und Hook ergänzt.
- Die echte lokale Secrets-Datei bleibt git-ignoriert und ist für Agenten
  read-denied.
- `.opencode/` gehört `warden`, weil die projektlokale oh-my-opencode-Konfiguration
  dort versioniert wird.
- Offene Abweichungen zwischen Hook und Laufzeit-Sicht:
  - Der Laufzeit-`warden` darf zusätzlich `.github/**` schreiben (der Hook nur
    `.github/workflows/` und `.github/dependabot.yml`) sowie `services/db/**`
    und `services/otel/**`, die der Hook für `warden` nicht kennt.
  - Der Laufzeit-`smith` darf mehr als der Hook: neben `services/`,
    `pyproject.toml` und `uv.lock` auch `src/`, `crates/`, `Cargo.toml`,
    `Cargo.lock`, `package.json`, `package-lock.json`, `tsconfig.json`,
    `tsconfig.*.json`, `eslint.config.js` und `.prettierrc.json`.

### Bash als Grenze der Schreibhoheit

Die Schreibhoheit wird durch die Werkzeuge `edit`/`write` und den Commit-Hook
durchgesetzt, nicht durch `bash`. `bash` ist deshalb eine eigene Grenze, die
separat gehärtet wird.

Die nativen Agenten-Permissions in `opencode.jsonc`
(`agents.<id>.permissions`) für `orchestrator`, `judge`, `prover`, `smith` und
`warden` nutzen Default-Deny mit gezielten Allows.

Voraussetzung war ein Host-Reload: Vor dem Reload sperrte die
Default-Deny-Struktur in Subagenten-Sitzungen alle Shell-Kommandos; nach dem
Reload funktionieren die erlaubten Kommandos.

Für den `orchestrator` umfasst die `bash`-Allowlist im Block `orchestrator`
von `opencode.jsonc`:

- **Git:** `git worktree`, `git merge`, `git branch`, `git status`,
  `git log`, `git diff`, `git show`, `git rev-parse`, `git ls-files`.
- **Backlog-CLI:** `backlog task list`, `backlog task view`,
  `backlog milestone list`, `backlog …` und `scripts/backlog.sh …`.

Alle übrigen `bash`-Kommandos sind Default-Deny. Die `shell`-Regeln desselben
Blocks nennen zusätzlich das allgemeine Muster `*git *` sowie `backlog *`,
`*backlog.sh*` und `git log*`. Unabhängig von diesen technischen Mustern gilt
die Prozessregel: Dateiänderungen, Commits, Pushes und die Aufräumarbeiten
nach dem Merge (Worktree entfernen, `git worktree prune`, Branch löschen)
delegiert der Orchestrator an die zuständige Lane; direkt führt er nur die
freigegebenen Befehle aus. Backlog-Pflege erfolgt nur über die CLI, nicht
durch direkte Dateizugriffe auf `backlog/`.

Probes (belegt):

- `judge`: `git status`, `pytest` und `shellcheck` erlaubt; `git branch`
  verweigert.
- `prover`: `pytest`, `ruff`, `pyright`, `git status`, `git log`, `find` und
  `head` erlaubt; `git commit` verweigert.
- `smith`: `pytest`, `ruff`, `pyright`, `uv --version` und `ls` erlaubt;
  `git add` verweigert.
- `warden`: `podman ps`, `sed -n`, `pytest` und `shellcheck` erlaubt; `sed -i`
  und `git commit` verweigert; `.gitignore` unverändert.

Beobachtung: Die Engine lässt einzelne harmlose Lesebefehle (z. B. `ls`) auch
zu, wenn sie nicht explizit in der Allowlist stehen. Die Allowlist ist damit
eine Obergrenze für Schreib- und Wirkbefehle, keine vollständige Positivliste.

Restlücken bleiben: Interpreter-Einzeiler, Projekt-Skripte (`scripts/*.sh` kann
intern committen) und Heredocs. Gehärtet wird weiter über Denies und die
Rollen-Schreibhoheit.

`TASK-33.2` ist damit abgeschlossen.

Praktischer Befund aus einem echten Gate-Lauf (TASK-34.12, PASS):

- Verkettete Kommandos (`&&`, `;`, Pipes) werden nur erlaubt, wenn jedes Segment
  erlaubt ist.
- `git branch --show-current` ist bewusst nicht erlaubt, weil sonst die
  Schreibvariante `git branch -D` mit erlaubt wäre; der erlaubte Weg ist
  `git rev-parse --abbrev-ref HEAD`.
- Der Schreibvorgang für das Vote-File kann vom Security-Sentinel blockiert
  werden, wenn dessen Inhalt einen sensiblen Dateinamen als Klartext enthält;
  dann wird der Inhalt umgeschrieben.

### Validierungsmatrix (erwartetes Verhalten)

Die Muster sind Textvergleiche auf dem Kommando-String; ein Deny greift nur,
wenn das Muster im Kommando vorkommt. Die Matrix beschreibt daher das
erwartete Verhalten (Muster-Matching) der `bash`-Allowlist; die empirische
Prüfung erfolgt in einer neu gestarteten Sitzung mit der geänderten
Konfiguration.

| Kommando | erwartet |
| --- | --- |
| `git status`, `git log`, `git diff`, `git show`, `git rev-parse`, `git ls-files` | allow |
| `git worktree list`, `git branch --list`, `git merge --no-ff x` | allow |
| `backlog task list --plain`, `backlog milestone list --plain`, `scripts/backlog.sh task view x` | allow |
| `git commit -m x`, `git add x`, `git push`, `git checkout x`, `rm x` | deny |
| `cd . && git commit -m x` | deny |
| `git -C . commit -m x` | deny |
| `git -c core.pager=cat commit -m x` | deny |
| `echo x \| git commit -F -` | deny |
| `bash -c "git commit -m x"` | deny |
| `eval "git push"` | deny |
| `find . -exec rm {} ;` | deny |
| `find . -delete` | deny |
| Interpreter-Einzeiler (`python -c "…"` mit beliebigem Code) | allow (Restlücke, offen) |
| `./scripts/release.sh` | allow (Restlücke, offen) |
