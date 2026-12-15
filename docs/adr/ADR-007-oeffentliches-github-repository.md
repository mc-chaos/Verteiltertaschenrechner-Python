# ADR-007: Öffentliches GitHub-Repository für die Veröffentlichung

- Datum: 2026-12-15
- Status: Akzeptiert

## Kontext

Das Projekt wurde bisher rein lokal betrieben. Die freigegebene Spezifikation
und der Umsetzungsplan sahen ausdrücklich kein GitHub-Remote vor; Integration
und Zusammenarbeit erfolgten ausschließlich über den lokalen Git-Workflow.

## Entscheidung

- Das Projekt wird als öffentliches GitHub-Repository unter
  `https://github.com/mc-chaos/Verteiltertaschenrechner-Python` veröffentlicht.
- Nur der Branch `main` wird veröffentlicht. Tags und weitere lokale Branches
  bleiben lokal.
- Die Integration bleibt lokal: Feature-Arbeit erfolgt in Worktrees, der Merge
  nach `main` erfolgt lokal mit `git merge --no-ff` nach grünen Checks. Das
  öffentliche Remote ist reine Veröffentlichung, kein Integrationspfad.

Verworfene Alternativen:

- **Rein lokaler Betrieb ohne Remote:** Bewahrt die ursprüngliche
  Selbstgeschlossenheit, macht das Projekt aber nicht öffentlich auffindbar
  und nachvollziehbar. Für die gewünschte Veröffentlichung genügt ein
  öffentliches Read-/Publish-Remote.
- **Vollständiger GitHub-Workflow (Pull Requests, externe CI):** Würde die
  Integration an GitHub koppeln und externe Runner erfordern. Das widerspricht
  dem Ziel, die bewährte lokale Integration beizubehalten.

## Konsequenzen

- **Positiv:** Der Stand auf `main` ist öffentlich einsehbar und
  reproduzierbar dokumentiert; die Historie wird öffentlich lesbar.
- **Positiv:** Der bestehende lokale Integrations-Workflow bleibt unverändert;
  Hooks, Qualitätsschranken und Merge-Gate gelten wie bisher.
- **Negativ:** Die Git-Historie auf `main` ist nach der Veröffentlichung
  öffentlich sichtbar. Es dürfen keine Secrets oder vertraulichen Daten ins
  Repository gelangen; `config/local-secrets.conf` bleibt ignoriert und nur
  `config/env-template` ist versioniert.
- **Betrieb:** Externe CI-Runner sind weiterhin kein Ziel. Der Push auf das
  öffentliche Remote erfolgt nur bewusst und auf ausdrückliche Anweisung des
  Menschen.

## Ablösung

Die Anti-Ziele „GitHub-Remote" in der freigegebenen Spezifikation
[`docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md`](../superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md)
und in
[`docs/superpowers/specs/2026-12-09-calcops-design.md`](../superpowers/specs/2026-12-09-calcops-design.md)
gelten für die Veröffentlichung nicht mehr. Die Dokumente selbst bleiben
unverändert.
