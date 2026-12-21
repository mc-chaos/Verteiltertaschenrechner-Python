# ADR-013: gRPC statt SOAP zwischen Frontend und Backend

- Datum: 2026-12-21
- Status: Akzeptiert
- Supersedes: [ADR-002](ADR-002-soap-frontend-backend.md)

## Kontext

[ADR-002](ADR-002-soap-frontend-backend.md) legt SOAP 1.1 mit WSDL zwischen
`frontend` und `backend` fest. In der Umsetzung brachte das manuellen XML-Code auf
beiden Seiten, eine generierte WSDL und einen eigenen Fault-Katalog, der
zusätzlich zu den SOAP-Standardfehlern gepflegt werden musste. Die
Direktive vom 2026-12-21 ersetzt diese interne Schnittstelle durch gRPC.

## Entscheidung

- Die interne Schnittstelle zwischen `frontend` und `backend` ist gRPC
  (proto3) über HTTP/2.
- Es gibt genau einen Service `CalculatorService` mit genau einem RPC
  `SubmitCalculation`.
- **Request:** `calculation_id`, `operand_a`, `operator`, `operand_b` als
  Strings. Die Decimal-Validierung bleibt in `services/shared/models.py`.
- **Response:** `calculation_id`, `status` (`accepted`).
- **Auth:** Bearer-Token in der gRPC-Metadata `authorization`, mit derselben
  Validierung wie bisher (`audience=backend`, Rollen `admin|user`).
- **Fehler-Mapping:**
  - `INVALID_ARGUMENT` – Validierung, ungültige UUID, Division durch 0,
    unbekannter Operator
  - `UNAUTHENTICATED` – fehlendes oder ungültiges Token
  - `PERMISSION_DENIED` – unzureichende Rolle
  - `UNAVAILABLE` – Überlast; Retry-Information statt des bisherigen
    `Retry-After`-Headers
  - `INTERNAL` – unerwarteter Serverfehler
- Das Backend behält einen HTTP-Health-Endpunkt. Der gRPC-Server lauscht
  intern auf Port `50051` (per Umgebung konfigurierbar).
- Generierte Stubs werden eingecheckt. `grpcio` und `protobuf` sind explizite
  Laufzeitabhängigkeiten, `grpcio-tools` ist Dev-Abhängigkeit.

## Konsequenzen

- **Positiv:** Ein Vertrag in einer Schemasprache, daraus generierte Clients und
  Server-Stubs statt manueller XML-Erzeugung und -Auswertung.
- **Positiv:** Die Statuscodes von gRPC bilden die Fehlerfälle explizit und
  standardisiert ab; ein projekteigener Fault-Katalog entfällt.
- **Negativ:** Neue Laufzeitabhängigkeiten (`grpcio`, `protobuf`) und ein
  zusätzlicher Generierungsschritt (`grpcio-tools`) im Entwicklungsablauf.
- `services/shared/soap_protocol.py` und der SOAP-Client entfallen; der
  WSDL-Endpunkt entfällt.
- `defusedxml` wird nur entfernt, wenn es nach der Migration sonst ungenutzt
  ist.
- Tests und Dokumentation werden auf gRPC migriert.
- Die asynchrone Verarbeitung (202-ACK, DB-Schreiben vor MQ-Publish) bleibt
  unverändert; siehe [ADR-001](ADR-001-stack-redis-streams.md) und
  [ADR-006](ADR-006-berechnungs-microservices.md).

## Verweise

- Abgelöst: [ADR-002](ADR-002-soap-frontend-backend.md)
- [Architektur](../architecture.md)
