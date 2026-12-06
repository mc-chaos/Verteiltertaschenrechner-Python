# ADR-001: Redis Streams statt AMQP oder NATS

- **Datum:** 2026-12-06
- **Status:** Akzeptiert

## Kontext

Zwischen `backend` und `frontend` müssen Berechnungsergebnisse korreliert über
eine `calculation_id` ausgetauscht werden. Das `frontend` muss auf ein Ergebnis
warten können, das möglicherweise erst kurz nach dem `202 Accepted` entsteht.
Ein klassischer AMQP-Broker (RabbitMQ) ist schwergewichtig und startet langsam;
NATS Core bietet ohne JetStream keine Pufferung zwischen Publish und Subscribe.

## Entscheidung

Es wird Redis 7 (`redis:7.4.1-alpine`) mit Streams eingesetzt. Der Worker schreibt
pro Berechnung in den Stream `calc:result:<calculation_id>` und setzt eine
Ablaufzeit von 60 Sekunden. Das `frontend` liest blockierend mit

```text
XREAD COUNT 1 BLOCK 5000 STREAMS calc:result:<calculation_id> 0-0
```

ab Stream-Beginn (`0-0`). Dadurch entsteht keine Subscribe-Race-Condition, selbst
wenn das Ergebnis vor dem ersten `XREAD` geschrieben wurde.

## Konsequenzen

- **Positiv:** minimaler Speicherbedarf, Start in etwa einer Sekunde,
  deterministisches Lesen ab `0-0`, ein Dienst weniger im Stack.
- **Positiv:** Redis liefert zugleich Server-Metriken für die
  Observability-Pipeline.
- **Negativ:** Streams sind kein vollwertiger Message-Broker für komplexe
  Routing-Szenarien. Das ist für diesen Anwendungsfall nicht erforderlich.
- **Sicherheit:** Redis läuft mit `--requirepass`, ohne Persistenz
  (`--save "" --appendonly no`) und ausschließlich im `core_net`.
