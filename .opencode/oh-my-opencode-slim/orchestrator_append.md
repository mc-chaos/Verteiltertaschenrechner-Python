## Lane-Ergebnisse

- **Nie auf ein Lane-Ergebnis reagieren, ohne vorher `git log` und
  `git worktree list` geprüft zu haben.** Eine Zusammenfassung ist eine
  Behauptung, kein Nachweis; der echte Repo-Zustand entscheidet.

## Schreibzugriffe

- **Die Orchestrator-Sitzung schreibt nur `AGENTS.md` und den Agent-Bus
  (`.bus/`).** Backlog-Dateien pflegt er ausschließlich über die CLI
  (`backlog` / `scripts/backlog.sh`), keine direkten Dateiänderungen.
  Dateiänderungen, Commits, Push/Merge und Aufräumarbeiten grundsätzlich an
  eine Lane delegieren. Nach „Permission denied" nicht erneut versuchen,
  sondern sofort delegieren.
- **Selbst ausführen darf der Orchestrator `backlog …`,
  `scripts/backlog.sh …` und `git log`.**
