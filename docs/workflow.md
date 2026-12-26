# Git-Workflow

## Grundmodell

Der Haupt-Checkout bleibt auf `main`. Jede Aufgabe wird in einem isolierten
Worktree unter `worktrees/<slug>/` auf einem eigenen Feature-Branch bearbeitet.
Das Projekt wird zusätzlich als öffentliches GitHub-Repository unter
`https://github.com/mc-chaos/Verteiltertaschenrechner-Python` veröffentlicht;
die Integration bleibt lokal.

```bash
# Worktree anlegen (Beispiel)
git worktree add worktrees/task-02-shared-core -b feature/TASK-02-shared-core
```

- `main` ist geschützt. `.githooks/hooks/pre-push/010-prevent-main-push` blockiert
  jeden Push auf `refs/heads/main` und verweist auf den lokalen Merge. Einzige
  Ausnahme ist der unten dokumentierte Veröffentlichungs-Push mit `--no-verify`.
- Feature-Branches folgen dem Muster `feature/TASK-<nr>-<slug>`.
- `worktrees/` ist git-ignoriert und bleibt unter der Git-Wurzel.

## Veröffentlichen (öffentliches GitHub-Remote)

Das öffentliche Remote dient ausschließlich der Veröffentlichung. Die
Integration bleibt lokal (siehe Merge-Gate). Für `origin/main` gilt
[ADR-008](adr/ADR-008-github-security-automation-und-pr-veroeffentlichung.md):
Der Pull-Request-Weg ist der Regelweg. ADR-008 wird nicht umgeschrieben (ADRs
sind unveränderlich) und gilt für den PR-Weg weiter; die in `AGENTS.md` benannte
Direkt-Push-Ausnahme wird hier dokumentiert.

- Einmalig in der Git-Wurzel das Remote anlegen:

  ```bash
  git remote add origin https://github.com/mc-chaos/Verteiltertaschenrechner-Python.git
  ```

- Benannte Ausnahme (AGENTS.md), nur auf ausdrückliche Anweisung des Menschen:
  Nach grünem Merge nach `main` darf der aktuelle Stand von `main` direkt
  veröffentlicht werden, wenn der Mensch die Veröffentlichung anordnet:

  ```bash
  git push --no-verify origin main
  ```

  Begründung des Bypasses: `.githooks/hooks/pre-push/010-prevent-main-push`
  schützt `main` vor versehentlichen Pushes. Die Veröffentlichung ist ein
  bewusster, vom Menschen angeordneter Vorgang, der in `AGENTS.md` ausdrücklich
  als Ausnahme zum PR-Weg benannt ist. Ohne ausdrückliche Anweisung des Menschen
  findet kein Push statt.

- Regelweg per Pull Request (gemäß ADR-008, ebenfalls nur auf Anweisung des
  Menschen): Branch von `main` anlegen, pushen und einen PR gegen `main` öffnen;
  nach grünen Checks als Merge-Commit integrieren.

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
3. Der Merge erfolgt lokal mit `git merge --no-ff`, damit die Task-Historie
   sichtbar bleibt.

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
Berechtigungen der Agenten in `.opencode/oh-my-opencode-slim.json` sind die
Laufzeit-Sicht davon und dürfen bewusst enger oder breiter sein; Abweichungen
werden in diesem Abschnitt dokumentiert.

| Rolle | Schreibrecht | Agent |
| --- | --- | --- |
| `orchestrator` | `AGENTS.md`, `backlog/` | `orchestrator` |
| `governance` | `docs/`, `README.md`, `CHANGELOG.md`, `.agents/`, `CLAUDE.md`, `LICENSE`, `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md`, `.github/CODEOWNERS` | `chronicler`, `documenter` |
| `smith` | `services/`, `pyproject.toml`, `uv.lock` | `smith` |
| `prover` | `tests/` | `prover` |
| `judge` | `review/judge/` (nur Vote-Files) | `judge` |
| `warden` | `podman-compose.yml`, `config/`, `scripts/`, `.githooks/`, `.tools/`, `opencode.jsonc`, `.megalinter.yaml`, `.yamllint`, `.markdownlint.yaml`, `.editorconfig`, `.gitignore`, `.dockerignore`, `.containerignore`, `.opencode/`, `Makefile`, `VERSION`, `skills-lock.json`, `.github/workflows/`, `.github/dependabot.yml` | `warden` |
| `backlog` | `backlog/` | `fast-generic` |

- Jeder Commit trägt einen `Role:`-Trailer; der Hook
  `.githooks/hooks/commit-msg/060-role-write-scope` prüft ihn.
- Der `orchestrator` darf `backlog …`, `scripts/backlog.sh …` und `git log`
  ausführen und den Backlog ausschließlich über die CLI pflegen. Direkte
  `edit`-/`write`-/`apply_patch`-Zugriffe auf `backlog/` sind gesperrt.
  `backlog/` in Tabelle und Hook bezeichnet die Commit-Pfadmenge für diese
  CLI-Änderungen; sie umfasst für den `orchestrator` `AGENTS.md` und `backlog/`.
- Für Backlog-Aufrufe außerhalb der Git-Wurzel und aus der
  Orchestrator-Sitzung ist `scripts/backlog.sh` Pflicht. Der Wrapper wechselt
  in die Git-Wurzel, bevor er die Backlog-CLI aufruft.
- Tabelle und Commit-Hook nennen dieselbe Pfadmenge: Für den `orchestrator`
  führen beide `AGENTS.md` und `backlog/`; die Tabelle ist die Quelle der
  Wahrheit, der Hook setzt sie durch.
- Die Beispiel-Vorlage der Umgebungsdatei ist derzeit nicht im Repository
  versioniert (versioniert ist `config/env-template` unter `config/`); deshalb
  führt der Hook sie nicht. Die Laufzeit-Berechtigungen in
  `.opencode/oh-my-opencode-slim.json` erlauben dem `warden` weiterhin jede
  `*.example`-Datei; bei künftiger Versionierung wird der Eintrag in Tabelle und
  Hook ergänzt.
- Die echte lokale Secrets-Datei bleibt git-ignoriert und ist für Agenten
  read-denied.
- `.opencode/` gehört `warden`, weil die projektlokale oh-my-opencode-Konfiguration
  dort versioniert wird.
- Offene Abweichungen zwischen Hook und Laufzeit-Sicht:
  - `.opencode`-`warden` darf zusätzlich `.github/**` schreiben (der Hook nur
    `.github/workflows/` und `.github/dependabot.yml`) sowie `services/db/**`
    und `services/otel/**`, die der Hook für `warden` nicht kennt.
  - `.opencode`-`smith` darf mehr als der Hook: neben `services/`,
    `pyproject.toml` und `uv.lock` auch `src/`, `crates/`, `Cargo.toml`,
    `Cargo.lock`, `package.json`, `package-lock.json`, `tsconfig.json`,
    `tsconfig.*.json`, `eslint.config.js` und `.prettierrc.json`.

### Bash als Grenze der Schreibhoheit

Die Schreibhoheit wird durch die Werkzeuge `edit`/`write` und den Commit-Hook
durchgesetzt, nicht durch `bash`. `bash` ist deshalb eine eigene Grenze, die
separat gehärtet wird.

Alle Rollen-Blöcke in `.opencode/oh-my-opencode-slim.json` – `orchestrator`,
`judge`, `prover`, `smith` und `warden` – nutzen Default-Deny mit Allowlist
(`"*": "deny"` plus Allows).

Voraussetzung war ein Host-Reload: Vor dem Reload sperrte die
Default-Deny-Struktur in Subagenten-Sitzungen alle Shell-Kommandos; nach dem
Reload funktionieren die erlaubten Kommandos.

Für den `orchestrator` umfasst die Bash-Allowlist `backlog …`,
`scripts/backlog.sh …` und `git log`; Backlog-Pflege erfolgt dabei nur über
die CLI, nicht durch direkte Dateizugriffe auf `backlog/`.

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
erwartete Verhalten (Muster-Matching). Die empirische Prüfung erfolgt in einer
neu gestarteten Sitzung mit der geänderten Konfiguration.

| Kommando | erwartet |
| --- | --- |
| `git status`, `git log`, `git diff` | allow |
| `git commit -m x` | deny |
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
