# Security Policy

Sicherheitslücken bitte **nicht** öffentlich melden – weder als Issue noch
als Pull Request. Die allgemeinen Sicherheitsregeln des Projekts stehen in
[docs/security.md](docs/security.md).

## Unterstützte Versionen

| Version | Unterstützt |
| ------- | ----------- |
| 0.1.0 | ✅ Ja |
| ältere  | ❌ Nein |

Die Tabelle beim ersten Release an die tatsächlichen Versionen anpassen.

## Schwachstelle melden

- Bevorzugt über die private Advisory-Funktion des Repositories
  („Report a vulnerability“ unter
  https://github.com/mc-chaos/Verteiltertaschenrechner-Python/security/advisories/new).
- Alternativ über das Repository
  https://github.com/mc-chaos/Verteiltertaschenrechner-Python
  (Maintainer-Kontakt über GitHub).

Bitte angeben:

1. Kurze Beschreibung der Schwachstelle und der betroffenen Komponente.
2. Schritte zur Reproduktion oder Proof-of-Concept.
3. Einschätzung der Auswirkung (Vertraulichkeit, Integrität, Verfügbarkeit).
4. Falls bekannt: betroffene Versionen und ein Vorschlag zur Behebung.

## Ablauf

- Der Eingang wird innerhalb von 48 Stunden bestätigt.
- Danach nennt der Maintainer einen Zeitplan für Prüfung, Behebung und
  koordinierte Veröffentlichung.
- Die Schwachstelle wird erst veröffentlicht, wenn eine Behebung verfügbar
  ist oder die Frist abgelaufen ist.

## Pflege

Diese Datei wird von den Rollen `documenter` und `chronicler` (Rolle
`governance`) gepflegt; die Schreibhoheit steht in
[docs/agents.md](docs/agents.md).
