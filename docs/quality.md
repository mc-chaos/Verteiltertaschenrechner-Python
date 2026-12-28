# Qualitätssicherung

## Werkzeuge

| Bereich | Werkzeug | Konfiguration |
|---|---|---|
| Python-Stil & Lint | `ruff` | `pyproject.toml` (`[tool.ruff]`) |
| Python-Typen | `pyright` | `pyproject.toml` (`[tool.pyright]`) |
| Python-Tests | `pytest` | calcops-API, Dispatch-Client und übrige Tests; `pyproject.toml` |
| Shell | `shellcheck` | Hook + CI-Skripte |
| Shell-Tests | `bats` | `tests/unit/*.bats` |
| TOML | `taplo` | `taplo check pyproject.toml uv.toml` |
| YAML | `yamllint` | `.yamllint` |
| JSON | `python3 -m json.tool` | pre-commit Hook |
| Markdown-Stil | `markdownlint` / MegaLinter | `.markdownlint.yaml`, `.megalinter.yaml` (optional) |
| Markdown-Links | `lychee` (optional) | `050-markdown-links`, offline |
| Secrets | `gitleaks` (optional) | `030-secret-scan`, Fallback-Muster |
| Rechtschreibung | `typos` (optional) | `040-typos`, nur Hinweis |
| Doku-Checks | `scripts/check-docs.sh`, `scripts/backlog-hygiene.sh`, `scripts/normalize-markdown.sh` | Befunde mit `--strict` als Exit `1`; `normalize-markdown.sh` korrigiert Einrückung |
| Projektstart | `scripts/lib/project-start-checks.sh` | Marker unter `docs/projekt-start/` |
| Umgebung | `scripts/doctor.sh` | Exit `0` bei gesunder Basis |

Alle Caches liegen projektlokal unter `tmp/` (`TMPDIR`, `UV_CACHE_DIR`,
`ruff_cache`, `pytest_cache`).

## Testpyramide

1. **Unit-Tests** (`tests/unit/`): Decimal-Arithmetik, calcops-HTTP-Vertrag,
   Konfiguration, Berechnung und OTel, Backend-Dispatch und Retry,
   Validierung, gRPC-Vertrag und Fehlerabbildung, Trace-Helfer, Hooks und
   `doctor.sh`.
2. **Integrationstests** (`tests/integration/`): echter gRPC-Pfad zwischen
   `frontend` und `backend` mit vier in-process calcops-Apps und HTTP-Dispatch,
   DB-before-MQ-Reihenfolge, Top-10-Verlauf, durchgängiger Trace samt Span-Link,
   OTLP-Weiterleitung und Readiness-Zähler für alle drei Signale.
3. **E2E-Tests** (`tests/e2e/`): Playwright gegen `http://localhost:8080`,
   horizontale Zweiteilung, Division durch `0`, OTLP-Signalzähler und
   gebündelter Browser-Trace-Export.

Die Observability-E2E-Prüfung wartet auf angenommene Traces, Metrikpunkte und
LogRecords und verlangt, dass keine Trace-Exporte fehlgeschlagen sind. Ein
Browser-Test prüft pro Interaktion einen Trace-POST mit den zugehörigen drei
Spans. Unit- und Integrationstests decken zusätzlich SQLCommenter-Kontext,
trace-korrelierte Logs, die OTLP-Gateway-Routen und die Anwendungsmetriken ab.

## Git-Hooks (Autohook)

- **pre-commit `010-quality-checks`:** `shellcheck` für alle Shell-Skripte und
  Hooks, `taplo check pyproject.toml uv.toml`, `yamllint` (ohne `backlog/`),
  Secret-Scan der gestagten Dateien, `ruff check` plus `ruff format --check`
  (sobald Python-Dateien gestagt sind), `pyright` (sobald Python-Dateien im
  Repository existieren) und `python3 -m json.tool` für alle versionierten
  `*.json`-Dateien.
- **pre-commit `020-hygiene`:** Konfliktmarker, Case-Kollisionen und Dateien
  über 1 MiB in gestagten Dateien.
- **pre-commit `030-secret-scan`:** gestagter Diff mit lokalem `gitleaks`, sonst
  Podman-Image `ghcr.io/gitleaks/gitleaks:v8.30.1`, sonst Minimal-Fallback auf
  bekannte Muster (mit Hinweis).
- **pre-commit `040-typos`:** Rechtschreibprüfung gestagter Textdateien, nur
  Hinweis, kein Blocker (übersprungen ohne `typos`).
- **pre-commit `050-markdown-links`:** offline Link-Check gestagter
  `*.md`-Dateien mit `lychee`, sonst Podman-Image, sonst Hinweis.
- **pre-commit `070-project-start`:** direkte Startpunkte (`git`, `backlog`,
  Meilenstein, `gh`, `lsp`, `mcp`) und Marker unter `docs/projekt-start/`;
  Waiver `<key>-entfaellt.ok` heben einzelne Punkte mit Begründung auf.
- **pre-commit `080-backlog-worktree`:** blockiert Commits mit gestagten
  Pfaden unter `backlog/` in verknüpften Worktrees; Backlog wird nur im
  Haupt-Checkout gepflegt (siehe
  [task-management.md](task-management.md#8-backlog-im-haupt-checkout)).
- **pre-commit `090-main-commit-guard`:** blockiert direkte Commits auf
  lokalem `main`; Merge-Commits mit `MERGE_HEAD` bleiben erlaubt
  (worktree-sicher über `--git-path MERGE_HEAD`). Ersetzt
  `020-protect-main`.
- **commit-msg `010-conventional-commits`:** validiert Conventional Commits.
- **commit-msg `060-role-write-scope`:** prüft `Role:`-Trailer und gestagte
  Pfade gegen die Schreibhoheit.
- **pre-push `010-prevent-main-push`:** blockiert Pushes auf `main` (und den
  Remote-Default-Branch); das Branch-Muster erlaubt
  `feature/TASK-<nr>(-<slug>)?`, `release/<name>` und
  `backlog/<YYYY-MM-DD>` (`BRANCH_PATTERN`/`BRANCH_CHECK` als Overrides).
- **pre-push `020-tag-version-consistency`:** prüft `refs/tags/v*` gegen die
  Version aus `pyproject.toml` (Fallback `package.json`, `VERSION`).
- **pre-push `030-uv-lock-check`:** `uv lock --check`, übersprungen ohne
  `uv.lock` oder `uv`.
- **pre-push `040-conventional-commits-range`:** prüft die tatsächlich
  gepushten Commit-Ranges gegen Conventional Commits (übersprungen ohne
  Remote-Default-Branch oder `cz`/`uvx`).
- **post-checkout `010-uv-sync` / post-merge `010-uv-sync`:** `uv sync
  --frozen --quiet`, No-Op ohne `uv.lock` oder `uv`.

Der Secret-Scan von `010-quality-checks` erkennt private Schlüssel, bekannte
Zugangsschlüssel- und Token-Präfixe sowie Zuweisungen an großgeschriebene
Variablennamen mit `PASSWORD`, `SECRET`, `API_KEY` oder `TOKEN` am Ende, wenn
der Wert mindestens zwölf Zeichen aus Buchstaben, Ziffern oder `+`, `/`, `=`,
`_`, `-` enthält. Damit werden auch 32-stellige hexadezimale Werte erkannt.
Platzhalter in spitzen Klammern sowie `$VAR` und `${...}` gelten dabei nicht
als echte Werte. `030-secret-scan` ergänzt den gestagten Diff um `gitleaks`
bzw. den Minimal-Fallback.

Installation:

```bash
bash .githooks/autohook.sh install
```

Der Dispatcher legt Wrapper mit dem Marker `Autohook wrapper` im gemeinsamen
Hook-Verzeichnis (`<git-common-dir>/hooks`) an und löst `.githooks/autohook.sh`
dynamisch über `git rev-parse --show-toplevel` auf. Dadurch funktionieren die
Hooks sowohl im Haupt-Checkout als auch in verlinkten Worktrees.

## Doku-, Backlog- und Projektstart-Skripte

- `scripts/check-docs.sh --strict`: prüft die Index-Verknüpfung der
  Top-Level-Dokumente, relative Links und Anker; Befunde führen mit `--strict`
  zu Exit `1`.
- `scripts/backlog-hygiene.sh [--strict]`: meldet veraltete
  `In Progress`-Tasks, offene PRs ohne passenden Task-Status, fehlende
  Meilenstein-Zuordnungen, mehrere aktive Meilensteine sowie `[epic]`-Tasks
  ohne Kinder; Warnungen führen nur mit `--strict` zu Exit `1`.
- `scripts/normalize-markdown.sh`: korrigiert ungerade Einrückung in
  Markdown-Dateien gemäß `.editorconfig`; Codeblöcke bleiben unangetastet.
- Projektstart-Marker: `docs/projekt-start/<key>.ok` für die 13 Punkte aus
  `070-project-start`; `docs/projekt-start/<key>-entfaellt.ok` dokumentiert
  begründete Waiver.
- `scripts/doctor.sh`: Startprobe, Hook-Wrapper, Python-3.12-`.venv` samt
  Kernimporten, Projektdateien, Versionsquelle, Branch-Muster,
  `skills-lock.json`, Worktrees, Backlog, Projektstart-Marker sowie
  Werkzeugauflösung über `PATH`, `~/.local/bin` und `~/.cargo/bin`. Hinweise
  aus `check-docs.sh` und `backlog-hygiene.sh` sind keine Fehler.

## Pflichtbefehle vor dem Merge

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pyright
.venv/bin/pytest tests/unit -q
shellcheck scripts/*.sh scripts/lib/*.sh .githooks/autohook.sh .githooks/hooks/*/*
taplo check pyproject.toml uv.toml
yamllint .
bats tests/unit/pre-commit-main-guard.bats tests/unit/autohook.bats \
  tests/unit/test_doctor_and_hooks.bats tests/unit/test_stack_up_secrets.bats
scripts/check-docs.sh --strict
scripts/skills-review-check.sh --strict
scripts/doctor.sh
```

## Pflicht-Header

Jedes Shell- und Python-Skript beginnt nach dem Shebang mit:

```text
# Linting: <befehl bzw. pfad>
# Testing: <befehl bzw. pfad>
# Frameworks: <werkzeuge>
```

## GitHub-Repository-Best-Practices (TASK-25)

Repo `mc-chaos/Verteiltertaschenrechner-Python`, lesend geprüft (2026-12-17):

- public, Default-Branch `main`, Issues an, Wiki/Discussions aus.
- Branch-Schutz auf `main` aktiv, aber `enforce_admins=false`,
  `required_approving_review_count=0`, `required_conversation_resolution=false`,
  keine Signaturpflicht; Force-Push und Löschen blockiert.
- Secret Scanning + Push Protection aktiv; Dependabot Security Updates aktiv;
  Code Scanning war zuletzt ohne Analyse (HTTP 404); der CodeQL-Workflow ist
  inzwischen eingecheckt (siehe „Umgesetzt").
- `.github/` mit Dependabot sowie CodeQL- und Dependency-Review-Workflows ist
  eingecheckt; keine Releases; Community-Profil 57 % (README und GPL-3.0
  vorhanden; CODE_OF_CONDUCT, CONTRIBUTING, Issue-/PR-Templates fehlen).

Abweichungen, priorisiert:

- hoch: Branch-Schutz zu locker (`enforce_admins=false`, 0 Required
  Approvals); Code Scanning: Workflow eingecheckt, aber noch keine Analyse in
  den Repo-Einstellungen.
- mittel: Community-Dateien fehlen; keine Commit-Signaturpflicht; Conversation
  Resolution aus.
- niedrig: Wiki/Discussions aus, keine Releases.

Schwesternprojekte (Rust, Java) über den Agent-Bus konsultiert: Dependabot
wöchentlich für paketmanager und `github-actions` (plus `docker`, sofern
Dockerfile-artig), CodeQL explizit für Python statt Default-Setup, Dependency
Review, OSV, Secret Scanning + Push Protection als Repo-Einstellung, Actions per
Commit-SHA pinnen, Least-Privilege-`permissions:` pro Workflow,
`persist-credentials: false`. Rust verwirft DevSkim als zu laut;
Dependabot-Major-Bumps werden bewusst selbst migriert statt blind gemergt.

Umgesetzt:

- `.github/dependabot.yml`: `uv` wöchentlich (Gruppe `opentelemetry` mit Muster
  `opentelemetry-*` und Gruppe `dev-dependencies`), `github-actions` wöchentlich;
  `docker` bewusst nicht, weil Dependabot nur Dockerfile-artige Dateien erkennt
  und die Images `Containerfile` heißen.
- `.github/workflows/codeql.yml`: Python, `security-extended`, PR + Push auf
  `main` + wöchentlich, Actions SHA-gepinnt.
- `.github/workflows/dependency-review.yml`: nur Pull Requests,
  `fail-on-severity: high`, Actions SHA-gepinnt.

Nur in den GitHub-Einstellungen setzbar (Mensch): Branch-Schutz verschärfen
(enforce_admins, Approvals, Conversation Resolution), Private Vulnerability
Reporting + SECURITY.md, `sha_pinning_required`, Community-Dateien.
