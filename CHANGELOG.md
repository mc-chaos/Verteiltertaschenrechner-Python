# Changelog

Alle nennenswerten Änderungen an diesem Projekt werden in dieser Datei dokumentiert.

Das Format orientiert sich an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/)
und das Projekt folgt [Semantic Versioning](https://semver.org/lang/de/).

## [Unreleased]

### Added

- Projekt-Fundament mit `.gitignore`, `.editorconfig`, `config/env-template` und
  `pyproject.toml`.
- Kanonische Python-3.12-Umgebung (`.venv`) mit reproduzierbarem `uv.lock`.
- Autohook-Git-Hooks unter `.githooks/`: `pre-push`-Schutz für `main`,
  Conventional-Commit-Prüfung und lokale Qualitätsschranken.
- `scripts/doctor.sh` zur Prüfung von Git-Wurzel, `.venv`, Konfiguration, Hooks,
  Backlog und Werkzeugen.
- Governance-Dokumentation: `AGENTS.md`, `README.md`, `docs/index.md`,
  Themen-Shards, ADRs und Agent-Memory-Wiki.
- Initialisiertes `backlog/`-Projekt mit den Tasks TASK-1 bis TASK-6.

<!--
Vorlage für kommende Einträge:

## [0.1.0] - JJJJ-MM-TT
### Added
- ...
### Changed
- ...
### Fixed
- ...
-->
