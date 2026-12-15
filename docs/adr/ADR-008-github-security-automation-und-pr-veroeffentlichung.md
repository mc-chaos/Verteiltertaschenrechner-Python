# ADR-008: GitHub-Security-Automatisierung und PR-Veröffentlichung

- Datum: 2026-12-15
- Status: Akzeptiert

## Kontext

[ADR-007](ADR-007-oeffentliches-github-repository.md) hat die Veröffentlichung
des Projekts als öffentliches GitHub-Repository erlaubt, aber externe CI-Runner
ausdrücklich zum Nicht-Ziel erklärt. Die Integration blieb lokal, und `main`
wurde nach grünen Checks direkt veröffentlicht.

Der menschliche Nutzer will nun Dependabot und Security-Scanning auf GitHub
nutzen. Gleichzeitig soll `origin/main` nicht mehr direkt beschrieben werden,
sondern nur noch per Pull Request.

## Entscheidung

- GitHub Actions werden ausschließlich für Sicherheits-Automatisierung und
  Prüfungen genutzt (Dependabot, CodeQL, Dependency Review, Secret Scanning),
  nicht für Deployment oder Release.
- `origin/main` ist PR-geschützt. Pull Requests sind der einzige Schreibweg auf
  `origin/main`.
- Die lokale Integration bleibt maßgeblich: Feature-Arbeit erfolgt in Worktrees,
  der Merge nach `main` erfolgt lokal mit `git merge --no-ff` nach grünen Checks.
- Nach jedem PR-Merge wird `main` per Fast-Forward mit `origin/main` synchron
  gehalten.

Verworfene Alternativen:

- **Direkter Push auf `origin/main` wie in ADR-007:** Einfach, aber ohne
  PR-Prüfungen und ohne den vom Menschen gewünschten Schutz des
  Veröffentlichungszweigs.
- **Vollständiger GitHub-CI-Workflow inklusive Build/Deploy:** Würde die
  Integration an GitHub koppeln und über die gewünschte
  Security-Automatisierung hinausgehen. Deployment bleibt kein Ziel.

## Konsequenzen

- **Positiv:** Sicherheitsprüfungen laufen automatisiert auf GitHub; Pull
  Requests machen Änderungen an `origin/main` nachvollziehbar.
- **Positiv:** Die lokale Integration und die bestehenden Hooks bleiben
  maßgeblich für Commits und Merge-Gate.
- **Negativ:** Workflows laufen auf GitHub-Runnern; damit wird für diese
  Security-Automatisierung externe CI-Infrastruktur genutzt.
- **Betrieb:** `.github/` wird versioniert. Die lokalen Hooks bleiben für
  Commits aktiv. Die Dokumentation in
  [`docs/workflow.md`](../workflow.md) wird ergänzt.

## Ablösung

Für die Security-Automatisierung gilt das Nicht-Ziel „externe CI-Runner" aus
[ADR-007](ADR-007-oeffentliches-github-repository.md) und
[`docs/PROJECT.md`](../PROJECT.md) nicht mehr; für Deployment bleibt es
bestehen.
