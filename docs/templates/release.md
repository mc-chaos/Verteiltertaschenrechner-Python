# Vorlage für einen Release-Task

[README](../../README.md) → [docs/index.md](../index.md) →
**templates/release.md**

Ein Release ist ein Task ohne Ebenenpräfix mit dem CLI-Typ `chore`. Es gehört
zu einem Release-Branch. Verbindlich sind die Regeln in
[workflow.md](../workflow.md), insbesondere die
[Versionierung](../workflow.md#versionierung) (Semantic Versioning,
`CHANGELOG.md` nach Keep a Changelog) und der
[Pull-Request-Weg](../workflow.md#veröffentlichen-öffentliches-github-remote).

## Felder und Titel

- **Titel:** `{{release-ergebnis}}` — ohne Ebenenpräfix.
- **CLI-Typ:** `chore`.
- **Meilenstein:** `{{meilenstein-kennung}}`.
- **Assignee:** `{{rolle}}`.
- **Versionsquelle:** `[project].version` in `pyproject.toml`.
- **Zielversion:** `{{version-aus-versionsquelle}}`.

Der Branch folgt dem Projekt-Workflow: `feature/TASK-<nr>-<slug>` für die
Task-Arbeit beziehungsweise `release/<name>` als temporärer PR-Zweig
(siehe [workflow.md](../workflow.md#grundmodell)).

## Beschreibung und Abnahmekriterien

### Release-Umfang

{{release-umfang-und-relevante-commits}}

### Abnahmekriterien

- Die Zielversion in `[project].version` (`pyproject.toml`) entspricht der
  Release-Entscheidung und dem Tag `v{{version}}`.
- `CHANGELOG.md` ist im Format Keep a Changelog aktualisiert; die Änderungen
  stehen unter der Zielversion beziehungsweise unter `[Unreleased]`.
- Vor dem ersten Release ist ein Baseline-Tag mit `v` plus dem vollständigen
  Wert der Versionsquelle vorhanden.
- Der Release-Branch wurde als Pull Request geöffnet und die Checks wurden
  abgewartet.
- Nach dem Merge liegt auf `main` der Tag `v{{version}}`; er entspricht exakt
  `v` plus dem vollständigen Wert der Versionsquelle.

## Ablauf

1. Release-Branch und Worktree anlegen (`release/<name>` für den PR-Zweig
   beziehungsweise `feature/TASK-<nr>-<slug>` für die Task-Arbeit).
2. Version in `pyproject.toml` (`[project].version`) anheben.
3. `CHANGELOG.md` manuell im Format Keep a Changelog aktualisieren.
4. Release-Änderung mit passendem Conventional Commit (`bump(release): …`
   oder `chore(release): …`) inklusive `Role:`-Trailer committen und den
   Branch pushen.
5. Pull Request gegen `main` öffnen; die Checks abwarten und den PR nach
   grünen Gates mergen. Die PR-Befehle stehen in
   [workflow.md](../workflow.md).
6. Auf `main` den Tag `v{{version}}` setzen und veröffentlichen.

Ein Baseline-Tag vor dem ersten Release verwendet ebenfalls `v` plus den
vollständigen Versionswert einschließlich eines vorhandenen Pre-Release-Suffixes.
Der Tag muss exakt zum Quellwert passen.

## CLI-Kommando

```bash
backlog task create "{{release-ergebnis}}" \
  --type chore \
  --description "{{release-umfang-und-zielversion}}" \
  --assignee {{rolle}} \
  --milestone {{meilenstein-kennung}} \
  --ref docs/workflow.md \
  --ac "{{versionsquelle-und-zielversion-sind-abgeglichen}}" \
  --ac "{{changelog-ist-manuell-aktualisiert}}" \
  --ac "{{release-pr-ist-gemerged-und-tag-stimmt-exakt-mit-versionsquelle-ueberein}}"
```
