# ADR-002: SOAP 1.1 zwischen Frontend und Backend

- **Datum:** 2026-12-06
- **Status:** Akzeptiert; abgelöst durch [ADR-013](ADR-013-grpc-statt-soap.md)

> **Fortschreibung:** Das `frontend` unterscheidet inzwischen Auth-Faults des
> Backends (HTTP `401`/`403` oder Fault mit Token-/Scope-Bezug) von fachlichen
> Client-Faults: Auth-Faults werden auf `HTTP 502` mit sprechendem `detail`
> abgebildet, echte Client-Faults bleiben `HTTP 422`. Der umgesetzte Stand steht
> im [Abschnitt gRPC (intern) der Architektur](../architecture.md#grpc-intern)
> (`services/frontend/soap_client.py`, `services/frontend/app.py`).

> **Fortschreibung (HTTP-Status der SOAP-Faults):** Das HTTP-Binding von SOAP 1.1
> sieht für Faults `500 Internal Server Error` vor. Das `backend` weicht davon
> bewusst ab und antwortet auf einen Fault mit differenzierten Statuscodes:
> `400` für fachliche Client-Faults und ungültigen `Content-Length` (Standardwert
> `_FAULT_STATUS`), `401` für fehlendes oder ungültiges Bearer-Token (mit
> `WWW-Authenticate`), `403` für unzureichenden Scope oder unzulässige Rolle,
> `413` bei Überschreitung des 64-KiB-Größenlimits, `415` bei nicht
> unterstütztem `Content-Type` sowie `503` für einen nicht initialisierten
> Dienst und Worker-Überlast (mit `Retry-After: 5`). Begründung: `400` markiert
> Client-Fehler, `401`/`403` trennen Authentifizierung von Autorisierung,
> `413`/`415` benennen Request-Grenzen und `503` signalisiert Überlast samt
> Retry-Hinweis; ein einheitliches `500` würde diese Unterscheidung für
> Proxys, Auth-Schichten und Laststeuerung im Stack verwischen. SOAP-Clients
> werten ohnehin den Fault-Body (`faultcode`, `faultstring`) aus, sodass die
> Abweichung interoperabel bleibt. Belegt in `services/backend/app.py`
> (`_soap_fault_response`, `status_code=`-Aufrufe).

## Kontext

Die interne Kommunikation zwischen `frontend` und `backend` soll bewusst anders
sein als die öffentliche JSON/HTTP-Schnittstelle. Das Projekt soll einen
formalen, vertragsbasierten Dienst demonstrieren und dabei eine klar definierte
Fehlersemantik besitzen.

## Entscheidung

Das `backend` stellt eine SOAP-1.1-Schnittstelle mit WSDL bereit:

- `GET /ws/calculator.wsdl` liefert die WSDL-1.1-Spezifikation.
- `POST /ws/calculator` nimmt `SubmitCalculation` entgegen.
- Namespace: `urn:verteilter-taschenrechner:soap:v1`.
- Gültige Aufträge werden synchron mit `202 Accepted` bestätigt; die Berechnung
  läuft asynchron.
- Ungültige Aufträge (z. B. Division durch `0`, XXE) liefern einen
  standardkonformen `<soapenv:Fault>` mit `soapenv:Client`.
- Das `frontend` bildet Client-Faults auf `HTTP 422` ab; Server-Faults (auch
  `503` Überlast) auf `HTTP 503` mit dem vom Backend gelieferten `Retry-After`
  (Fallback 5 s, wenn der Header fehlt).
- XML wird ausschließlich mit `defusedxml.ElementTree` geparst.

## Konsequenzen

- **Positiv:** klarer Vertrag, formale WSDL, saubere Trennung von synchroner
  Validierung und asynchroner Verarbeitung.
- **Positiv:** Fehlerfälle sind explizit und testbar.
- **Negativ:** SOAP ist schwergewichtiger als JSON. Der Mehraufwand ist hier
  gewollt und auf die interne Strecke begrenzt.
- **Sicherheit:** `defusedxml` verhindert XXE und Entity-Expansion. Der
  SOAP-Endpunkt ist nur im `core_net` erreichbar.
