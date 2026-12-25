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

- **pre-push:** blockiert Pushes auf `refs/heads/main`.
- **commit-msg:** validiert Conventional Commits.
- **pre-commit:** `shellcheck` für alle Shell-Skripte und Hooks,
  `taplo check pyproject.toml uv.toml`, `yamllint` (ohne `backlog/`),
  Secret-Scan der gestagten Dateien, `ruff check` plus `ruff format --check`
  (sobald Python-Dateien gestagt sind), `pyright` (sobald Python-Dateien im
  Repository existieren) und `python3 -m json.tool` für alle versionierten
  `*.json`-Dateien.

Der Secret-Scan erkennt private Schlüssel, bekannte Zugangsschlüssel- und
Token-Präfixe sowie Zuweisungen an großgeschriebene Variablennamen mit
`PASSWORD`, `SECRET`, `API_KEY` oder `TOKEN` am Ende, wenn der Wert mindestens
zwölf Zeichen aus Buchstaben, Ziffern oder `+`, `/`, `=`, `_`, `-` enthält.
Damit werden auch 32-stellige hexadezimale Werte erkannt. Platzhalter in
spitzen Klammern sowie `$VAR` und `${...}` gelten dabei nicht als echte Werte.

Installation:

```bash
bash .githooks/autohook.sh install
```

Der Dispatcher löst `.githooks/autohook.sh` dynamisch über
`git rev-parse --show-toplevel` auf. Dadurch funktionieren die Hooks sowohl im
Haupt-Checkout als auch in verlinkten Worktrees.

## Pflichtbefehle vor dem Merge

```bash
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pyright
.venv/bin/pytest tests/unit -v
shellcheck scripts/*.sh .githooks/autohook.sh .githooks/hooks/*/*
taplo check pyproject.toml uv.toml
bats tests/unit/test_doctor_and_hooks.bats
bats tests/unit/test_stack_up_secrets.bats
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
