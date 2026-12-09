# ADR-006: Berechnungs-Microservices für die Grundrechenarten

- Datum: 2026-12-09
- Status: Akzeptiert

## Kontext

Das Backend berechnet Ergebnisse derzeit selbst. Die Berechnung soll auf vier
interne Services für Addition, Subtraktion, Multiplikation und Division
aufgeteilt werden, ohne den SOAP-Vertrag zwischen Frontend und Backend zu
ändern. Alle Services verwenden denselben Dezimal-Vertrag.

## Entscheidung

- Das Backend leitet Berechnungen per HTTP/1.1 und JSON an den jeweils
  zuständigen Service weiter. Der SOAP-Vertrag nach außen bleibt bestehen.
- Alle vier Services werden aus einem gemeinsamen Python-3.12-Image gestartet.
  Sie teilen den Berechnungskern und unterscheiden sich zur Laufzeit durch den
  fest konfigurierten Operator.
- Der Backend-Client wiederholt Transportfehler, Zeitüberschreitungen und
  `5xx`-Antworten höchstens drei Versuche lang, mit Backoff von `150 ms` und
  `400 ms`. `4xx` wird nicht wiederholt, sondern wie ein interner Fehler sofort
  über den bestehenden Fehler-Stream gemeldet.
- Die vollständige Spezifikation steht in
  [der Spezifikation](../superpowers/specs/2026-12-09-calcops-design.md).

Verworfene Alternativen:

- **SOAP 1.1 mit eigener WSDL je Service:** Für einen internen Aufruf mit
  zwei Operanden und einem Ergebnis wäre ein eigener SOAP-/WSDL-Vertrag für
  jeden Service zusätzlicher Vertragsaufwand. HTTP/JSON genügt; SOAP bleibt
  auf der bestehenden Außenstrecke.
- **gRPC:** Ein weiteres internes Protokoll ist für den festgelegten
  Request-Response-Vertrag nicht erforderlich und würde zusätzliche
  Protokoll- und Schema-Integration einführen.
- **Vier separate Images:** Die Services teilen Implementierung und
  Python-Laufzeit; nur der Operator unterscheidet ihre Prozesse. Separate
  Images würden denselben Build-Inhalt vervielfachen.
- **Replikate statt vier Operator-Diensten:** Replikate desselben Operators
  ersetzen nicht die anderen Grundrechenarten. Jeder Dienst muss eine andere
  fest konfigurierte Operation bereitstellen.
- **Polyglot-Implementierung:** Ein gemeinsamer Python-Dezimalkern hält
  Zahlen- und Formatierungsregeln einheitlich. Mehrere Laufzeitsprachen
  erforderten getrennte Implementierungen.
- **Fehler-Stream ohne Retry:** Begrenzte Wiederholungen erlauben vor dem
  endgültigen Fehler einen erneuten Versuch bei Transportfehlern,
  Zeitüberschreitungen und `5xx`. Nach Ausschöpfung bleibt der Fehler-Stream
  erhalten.
- **Sofortiges `503` vor dem Annehmen:** Gültige SOAP-Aufträge werden
  asynchron mit `202` angenommen. Ein späterer Dispatch-Fehler wird deshalb
  über den bestehenden MQ-Fehler-Stream gemeldet, nicht synchron vor der
  Annahme.

## Konsequenzen

- **Positiv:** Die Berechnung ist pro Grundrechenart in einem eigenen Container
  isoliert; der externe SOAP-Vertrag und die Backend-Eingabevalidierung bleiben
  unverändert.
- **Positiv:** Ein gemeinsamer Dezimalkern bewahrt einheitliche
  Validierungs- und Formatierungsregeln.
- **Negativ:** Das Backend ist für erfolgreiche Berechnungen von einem der vier
  internen HTTP-Dienste abhängig. Ausfälle werden nach begrenzten Wiederholungen
  als Fehler-Stream sichtbar.
- **Betrieb:** Das gemeinsame Image wird viermal mit jeweils festem Operator
  betrieben; Backend-Readiness bleibt unabhängig von der Gesundheit dieser
  Rechendienste.
