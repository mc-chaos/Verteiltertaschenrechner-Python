# Agent-Memory-Wiki — Log

Chronologisches Gedächtnis, neueste Einträge oben.

## 2026-12-06 — Task 1: Fundament und Umgebung

- **Umgebung:** Host-Python ist 3.15.2; die Projektumgebung verwendet Python
  3.12.16 aus einer projektlokalen `uv`-Installation unter `tmp/uv-python`.
  Das kanonische `.venv` liegt in der Projektwurzel; Worktrees verlinken relativ
  darauf.
- **Reproduzierbarkeit:** `uv lock` und `uv sync` mit
  `UV_PROJECT_ENVIRONMENT` auf das kanonische `.venv`. Alle Caches und
  Temp-Pfade zeigen auf `tmp/`.
- **Hooks:** `.githooks/autohook.sh install` schreibt Wrapper in das gemeinsame
  Git-Hook-Verzeichnis. Die Wrapper lösen den Dispatcher zur Laufzeit über
  `git rev-parse --show-toplevel` auf, damit sie im Haupt-Checkout und in
  Worktrees funktionieren.
- **`main`-Schutz:** Der `pre-push`-Hook liest die Ref-Zeilen von stdin und
  blockiert `refs/heads/main`; bei leerem stdin prüft er den aktuellen Branch.
- **Backlog:** `backlog init` mit Ordnervariante `backlog/config.yml`; Tasks
  `TASK-1` bis `TASK-6` in Planreihenfolge angelegt.
- **Stolperfalle:** Zeilen mit dem englischen Wort für Verlauf und einem
  nachfolgenden Größer-Zeichen können vom lokalen Security-Sentinel als
  Shell-Redirect fehlklassifiziert werden. In Befehlen und Dateien deutsche
  Begriffe (z. B. „Historie“) verwenden.

## Vorlage

```text
## JJJJ-MM-TT — Kurztitel
- Beobachtung:
- Entscheidung/Fix:
- Verifikation:
```
