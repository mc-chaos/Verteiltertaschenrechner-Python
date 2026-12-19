# ADR-002: SOAP 1.1 zwischen Frontend und Backend

- **Datum:** 2026-12-06
- **Status:** Akzeptiert

> **Fortschreibung:** Das `frontend` unterscheidet inzwischen Auth-Faults des
> Backends (HTTP `401`/`403` oder Fault mit Token-/Scope-Bezug) von fachlichen
> Client-Faults: Auth-Faults werden auf `HTTP 502` mit sprechendem `detail`
> abgebildet, echte Client-Faults bleiben `HTTP 422`. Der umgesetzte Stand steht
> im [SOAP-Abschnitt der Architektur](../architecture.md#soap-11-intern)
> (`services/frontend/soap_client.py`, `services/frontend/app.py`).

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
