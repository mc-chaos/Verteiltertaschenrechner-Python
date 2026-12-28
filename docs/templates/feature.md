# Feature: {{titel}}

Vor einer Umsetzung erstelle einen Plan im Feld `--plan` des Backlog-Tasks oder
ergänze ihn direkt im Task. Er umfasst betroffene Dateien, Vorgehen, Risiken und
Randfälle. Der Plan gehört nicht nach `docs/SPECS.md`. Nur der Haupt-Agent klärt
offene Fragen mit dem Menschen; Subagenten fragen nicht.
Die Spezifikation selbst steht in `docs/SPECS.md` und wird vor der Umsetzung
fortgeschrieben (bei einer Verhaltensänderung als Spec-Delta); erst danach
entstehen Test und Code.

> Die eigentlichen Tasks werden im Task-Management-Tool **backlog.md** abgelegt
> (CLI `backlog`), nicht in diesem Template. Siehe
> [Task-Management](../task-management.md).

## Kontext / Problem

{{warum-ist-das-feature-noetig}}

## Ziel

{{gewuenschtes-ergebnis}}

## Anforderungen

- {{anforderung-1}}

## Akzeptanzkriterien

- [ ] {{messbares-kriterium-1}}
- [ ] {{messbares-kriterium-2}}

## Nicht im Scope

- {{bewusst-ausgeschlossen}}

## Randbedingungen

- {{technik-zeit-abhaengigkeiten}}

## Referenzen

- `docs/SPECS.md`
- `docs/architecture.md`
