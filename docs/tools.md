# Werkzeuge und Bezugsquellen

[README](../README.md) → [docs/index.md](index.md) → **tools.md**

## 1. Zweck und Geltungsbereich

Diese Datei führt die Bezugsquellen und die Werkzeuge des Projekts. Sie ist
die Pflegestelle für alles, was das Projekt von außen bezieht oder als
Binary beziehungsweise Paket bereitstellt: Agent Skills, Python-Abhängigkeiten,
Language Server, Container-Images und Werkzeuge, die die Hooks oder Skripte
aufrufen.

**Bewusst ohne Versionsnummern.** Hier steht, woher etwas kommt und wie es
projektlokal beschafft wird — nicht, in welcher Version. Versionsangaben in
einer Dokumentation veralten schneller, als sie gepflegt werden, und führen
dazu, dass veraltete Versionen installiert werden. Wo eine Version festgehalten
werden muss, gehört sie in die Abhängigkeitsdatei des Projekts
(`pyproject.toml`, `uv.lock`), in `skills-lock.json`, in die Containerfiles
beziehungsweise `podman-compose.yml`. Die Hooks pinnen keine Container-Images;
sie arbeiten mit den lokalen Werkzeugen.

## 2. Bezugsquellen

| Gegenstand | Quelle | Lizenz | Ablage im Projekt |
| --- | --- | --- | --- |
| Python-Abhängigkeiten | PyPI über `uv`, deklariert in `pyproject.toml` und gepinnt in `uv.lock` | je Paket | `.venv/` (nicht versioniert) |
| Agent Skills | je Skill in `skills-lock.json` und [suggested_skills.md](suggested_skills.md) | je Quelle, als `LICENSE` im Skill-Verzeichnis | `.agents/skills/<name>/` |
| Language Server | siehe Abschnitt 3 und [lsp.md](lsp.md) | je Werkzeug | `.venv/` oder `.tools/` |
| Container-Images | in `podman-compose.yml` und den Containerfiles mit festen Tags referenziert (kein `:latest`) | je Image | werden von Podman geladen, nicht versioniert |
| Host-Werkzeuge der Qualitätsschranken | Systeminstallation beziehungsweise `~/.local/bin` (`shellcheck`, `taplo`, `yamllint`, `bats`, `podman`, `podman-compose`, `gh`) | je Werkzeug | `PATH` beziehungsweise `~/.local/bin`; `scripts/doctor.sh` prüft die Verfügbarkeit |

Der `pre-commit`-Hook startet keine eigenen Container: Der Secret-Scan ist ein
Shell-Muster im Hook (`010-quality-checks`), nicht `gitleaks`; ein
Markdown-Link-Check per `lychee` ist derzeit nicht eingebunden.

## 3. Werkzeuge

Alle Python-Werkzeuge werden projektlokal über `uv sync` in `.venv`
bereitgestellt; globale `pip`-/`npm`-Installationen sind für sie nicht
vorgesehen.

| Werkzeug | Zweck | Projektlokale Beschaffung | Aufruf |
| --- | --- | --- | --- |
| `ruff` | Python-Lint und Formatierung | in `pyproject.toml` (`dev`), `uv sync` | `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .` |
| `pyright` | Python-Typisierung und Language Server | in `pyproject.toml` (`dev`), `uv sync` | `.venv/bin/pyright`, `.venv/bin/pyright-langserver --stdio` |
| `pytest`, `pytest-asyncio` | Unit-, Integrations- und E2E-Tests | in `pyproject.toml` (`dev`), `uv sync` | `.venv/bin/pytest tests/unit -v` |
| `playwright` | Browser-E2E-Tests | in `pyproject.toml` (`dev`), `uv sync` | über `scripts/run-e2e.sh` |
| `robotframework`, `robotframework-requests` | optionale Acceptance-Tests | in `pyproject.toml` (`dev`), `uv sync` | `scripts/run-robot.sh` beziehungsweise `.venv/bin/python -m robot --outputdir tmp/robot tests/robot` |
| `grpcio-tools` | Generierung der gRPC-Stubs | in `pyproject.toml` (`dev`), `uv sync` | Build-Schritt der Proto-Generierung |
| `shellcheck` | Shell-Lint in Hook und Skripten | Systeminstallation (`PATH`, `~/.local/bin`, `~/.cargo/bin`) | `.githooks/hooks/pre-commit/010-quality-checks` ruft es auf |
| `taplo` | TOML-Validierung (`pyproject.toml`, `uv.toml`) | Systeminstallation | `.githooks/hooks/pre-commit/010-quality-checks` |
| `yamllint` | YAML-Lint (ohne `backlog/`) | Systeminstallation | `.githooks/hooks/pre-commit/010-quality-checks` |
| `bats` | Tests für Shell-Skripte und Hooks | Systeminstallation | `bats tests/unit/test_doctor_and_hooks.bats` |
| `podman`, `podman-compose` | Container-Stack und E2E-Läufe | Systeminstallation (Rootless Podman auf Fedora) | `scripts/stack-up.sh`, `scripts/run-e2e.sh` |
| `gh` | GitHub-CLI für PR- und Repo-Arbeit | Systeminstallation | siehe [workflow.md](workflow.md) |
| `python-lsp-server` | Alternative für Python-LSP | optional `uv add --dev python-lsp-server` | `uv run pylsp` |
| `robotframework-lsp` | Language Server für Robot Framework | optional `uv add --dev robotframework-lsp` | `uv run robotframework_ls` |
| `marksman` | optionaler Language Server für Markdown | Release-Binary nach `.tools/marksman` legen (`tools/`-Verzeichnis ist derzeit nicht angelegt) | `.tools/marksman server` |

### Marksman (optional)

Marksman ist ein eigenständiges Binary; die Releases liefern fertige Binaries
für Linux, macOS und Windows. Nach dem Download umbenennen, ausführbar machen
und nach `.tools/marksman` legen. Marksman braucht einen Projektwurzelordner:
Entweder ein Git-Repository oder eine `.marksman.toml` im Wurzelverzeichnis.
Ohne sie arbeitet der Server im Einzeldateimodus und findet keine Verweise über
Dateigrenzen hinweg.

### robotframework-lsp (optional)

Das PyPI-Paket heißt `robotframework-lsp`, das Kommando dagegen
`robotframework_ls` — mit `ls`, nicht `lsp`. Der Server startet ohne Flag über
stdio; `--tcp`, `--host` und `--port` sind nur für einen TCP-Betrieb gedacht.
Lizenz: Apache-2.0. Das Paket zieht `robotframework` als Abhängigkeit nach. Das
Projekt ist in `pyproject.toml` bereits mit `robotframework` und
`robotframework-requests` ausgestattet; `robotframework-lsp` selbst ist nicht
installiert.

### Python-Umgebung in Worktrees

Das kanonische `.venv` liegt im Haupt-Checkout. Worktrees erzeugen einen
relativen Symlink (`ln -s ../../.venv .venv`), damit `.venv/bin/...` direkt
funktioniert; der `pre-commit`-Hook fällt andernfalls auf das `.venv` des
Haupt-Checkouts zurück (siehe [workflow.md](workflow.md#python-umgebung-in-worktrees)).

## 4. Pflege

- Jedes neue Werkzeug und jede neue Bezugsquelle bekommt eine Zeile in
  Abschnitt 2 oder 3 — ohne Versionsnummer.
- Wird eine Version gebraucht, gehört sie in die Abhängigkeitsdatei
  (`pyproject.toml`, `uv.lock`), in `skills-lock.json` oder in die
  Container-Konfiguration, nicht hierher.
- Ändert sich die Beschaffung eines Werkzeugs, wird die Zeile angepasst und
  der Aufruf in `opencode.jsonc`, im Hook oder im Skript geprüft.
- Die Konfiguration der Language Server steht in [lsp.md](lsp.md); diese Datei
  führt nur die Beschaffung.

## 5. Bezug zu anderen Dokumenten

- [lsp.md](lsp.md) — wie Language Server konfiguriert werden
- [suggested_skills.md](suggested_skills.md) — Agent Skills und ihre Quellen
- `skills-lock.json` — gepinnte Commits der Skills
- [quality.md](quality.md) — Hooks und Prüfwerkzeuge
- [AGENTS.md](../AGENTS.md) — verbindliche Projektregeln und Schnellbefehle
