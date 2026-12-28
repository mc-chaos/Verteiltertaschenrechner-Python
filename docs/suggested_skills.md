# Suggested Skills

Installierte Agent-Skills in diesem Projekt und ihre Herkunft. Der installierte
Stand ist in `skills-lock.json` gepinnt.

Skills liegen unter `.agents/skills/<skill-name>/`. Nicht portable
LLM-Verzeichnisse (`.claude/`, `.cursor/`) werden nicht versioniert; von
`.opencode/` wird ausschließlich die projektlokale
oh-my-opencode-Konfiguration versioniert (siehe [AGENTS.md](../AGENTS.md) und
[security.md](security.md)).

## Herkunft

Der vollständige Stand mit Herkunft, Lizenz, Hash und Review-Status aller
88 Skills steht im [Skill-Review-Register](skills-review.md). Die 84 Skills
mit Upstream-Quelle sind in `skills-lock.json` mit Quelle und Commit gepinnt;
die vier lokalen Skill-Kopien `agent-bus`, `bash-linux`, `bash-scripting`
und `verification-planning` haben keinen Lock-Eintrag.

## Installierte Skills

Die Tabelle gibt den Stand dieses Projekts wieder. Lizenzen sind im
`skills-lock.json` derzeit nicht als Feld hinterlegt und werden dort als
`unbekannt` geführt, bis sie aus der jeweiligen `LICENSE`-Datei ergänzt sind.

| Skill | Herkunft | Zweck | Lizenz |
|-------|----------|-------|--------|
| `async-python-patterns` | extern: `wshobson/agents` | Async-Python-Muster (asyncio, Nebenläufigkeit) | unbekannt |
| `python-anti-patterns` | extern: `wshobson/agents` | Typische Python-Anti-Muster erkennen und vermeiden | unbekannt |
| `python-code-quality` | extern: `laurigates/claude-plugins` | Python-Codequalität und Refactoring | unbekannt |
| `python-design-patterns` | extern: `wshobson/agents` | Entwurfsmuster in Python | unbekannt |
| `python-error-handling` | extern: `wshobson/agents` | Fehlerbehandlung in Python | unbekannt |
| `python-patterns` | extern: `affaan-m/ECC` | Python-Idiome und Muster | unbekannt |
| `python-performance-optimization` | extern: `wshobson/agents` | Performance-Optimierung in Python | unbekannt |
| `python-project-structure` | extern: `wshobson/agents` | Projektstruktur für Python-Projekte | unbekannt |
| `python-testing-patterns` | extern: `wshobson/agents` | Testmuster mit `pytest` | unbekannt |
| `python-type-safety` | extern: `wshobson/agents` | Typsicherheit mit Type Hints | unbekannt |
| `python-uv` | extern: `Mindrally/skills` | Paket- und Umgebungsverwaltung mit `uv` | unbekannt |
| `secrets-management` | extern: `wshobson/agents` | Umgang mit Secrets und Zugangsdaten | MIT |
| `sql-optimization-patterns` | extern: `wshobson/agents` | SQL-Optimierung für PostgreSQL | unbekannt |
| `supabase-postgres-best-practices` | extern: `supabase/agent-skills` | PostgreSQL-Best-Practices | unbekannt |
| `temporal-python-testing` | extern: `wshobson/agents` | Testmuster für Temporal und Python | unbekannt |

## Empfohlene Skills (nicht installiert)

Weitere Skills sind derzeit nicht eingetragen. Vor jeder künftigen
Installation gilt der Review-Prozess aus [skills-review.md](skills-review.md)
und dem Abschnitt „Governance“.

## Hinweise

- Nach der Installation prüfen, dass die Skills unter `.agents/skills/` liegen.
- Der installierte Stand ist in `skills-lock.json` gepinnt.
- `.agents/` wird von den Projekt-Lintern nicht erfasst: `ruff` und `pyright`
  prüfen nur `services/` und `tests/` (siehe `pyproject.toml`); so bleiben
  vendorte Fremd-Skills ausgenommen.
- Neue Skills vor Verwendung einem Security-Review unterziehen
  (siehe [AGENTS.md](../AGENTS.md) und [security.md](security.md)).

## Governance

- Quelle prüfen: Security-Audit, Reputation, keine Netzwerk- oder
  Credential-Zugriffe im Skill.
- Jeder installierte Skill steht mit Quelle und Commit in `skills-lock.json`.
- Kein Ersatz durch einen ähnlich klingenden Skill. Fehlt der passende Skill,
  wird er angefordert und der Task geht auf `Blocked`.
- Ungenutzte Skills entfernen — dieselbe Logik wie bei toter Dokumentation.
- Skills dürfen keine Gates, Hooks oder Schreibhoheit aushebeln.
- Installation ist eine neue Abhängigkeit: dokumentieren und prüfen.

## Skills installieren

Skills werden **immer projektlokal** installiert, nie global. Ein global
installierter Skill ist nicht Teil des Projekts, nicht gepinnt und auf keinem
anderen Rechner vorhanden.

```bash
cd <projekt-wurzel>
npx skills add <owner>/<repo>@<skill> -p -y
```

- `-p` erzwingt die projektlokale Installation. `-g` ist nicht zulässig.
- `-y` überspringt die Rückfrage. `--bypass-audit` ist **nicht** zulässig; die
  Sicherheitsprüfung der CLI ist Teil des Reviews.
- Der Skill landet in `.agents/skills/<name>/` und erhält einen Eintrag in
  `skills-lock.json`.

### Nach jeder Installation prüfen

`npx skills add` synchronisiert das Lockfile mit dem Bild der CLI und kann
dabei Skills entfernen, die es nicht kennt. Ein beobachteter Fall: Zwei
vorhandene Skills wurden im Haupt-Checkout gelöscht, während die Installation
in einem Worktree lief.

Deshalb gilt nach **jeder** Installation:

```bash
cd <haupt-checkout>
git status --short
```

Ist der Haupt-Checkout nicht leer, ist die Installation nicht fertig. Der
Zustand wird geprüft und entweder wiederhergestellt oder als eigene Änderung
committet — nie stillschweigend übernommen.

### Lockfile vervollständigen

Der CLI-Default trägt nicht alle Felder, die die Vorlage führt. Das aktuelle
`skills-lock.json` führt `commit`, `computedHash`, `skillPath`, `source` und
`sourceType`. Nach einer Installation sind zu ergänzen:

- `license` — aus der LICENSE-Datei im gepinnten Commit
- `skillPathScope` — `upstream` für externe, `project` für eigene Skills
- die LICENSE-Datei im Skill-Verzeichnis, wie bei den vorhandenen Skills

Fehlt eine Lizenz und lässt sie sich nicht ermitteln, steht `unbekannt` im
Lockfile. Erfunden wird nichts.
