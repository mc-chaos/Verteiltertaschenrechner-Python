#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_result_publisher.py
# Testing: pytest tests/unit/test_result_publisher.py
# Frameworks: ruff, pytest, redis

"""Unit-Tests für den Redis-Stream-Publisher und CalculationRecord (TASK-57).

Geprüft werden die atomare Pipeline (XADD MAXLEN 1, EXPIRE 60, execute),
die exakten Erfolgs- und Fehlerfelder sowie die Unveränderlichkeit des
CalculationRecord. Alle Redis-Zugriffe laufen über benannte Fake-Klassen.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, timezone
from typing import Any, Final, cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from services.backend.mq_publisher import ResultStreamPublisher
from services.shared.models import CalculationRecord

TRACEPARENT: Final[str] = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
UUID_BEISPIEL: Final[str] = "123e4567-e89b-12d3-a456-426614174000"
ERGEBNIS_KEY: Final[str] = f"calc:result:{UUID_BEISPIEL}"
CREATED_AT_UTC: Final[datetime] = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)


class FakeRedisPipeline:
    """Benannte Pipeline-Attrappe: protokolliert xadd, expire und execute der Reihe nach."""

    def __init__(self, execute_fehler: Exception | None = None) -> None:
        """Initialisiert die Pipeline mit einem optionalen execute-Fehler."""
        self.execute_fehler = execute_fehler
        self.reihenfolge: list[str] = []
        self.xadd_aufrufe: list[tuple[str, dict[str, str], int, bool]] = []
        self.expire_aufrufe: list[tuple[str, int]] = []
        self.execute_anzahl = 0

    def xadd(
        self,
        name: str,
        fields: Mapping[str, str],
        *,
        maxlen: int,
        approximate: bool,
    ) -> object:
        """Protokolliert den XADD-Befehl samt Feldern und Optionen."""
        self.reihenfolge.append("xadd")
        self.xadd_aufrufe.append((name, dict(fields), maxlen, approximate))
        return self

    def expire(self, name: str, time: int) -> object:
        """Protokolliert den EXPIRE-Befehl."""
        self.reihenfolge.append("expire")
        self.expire_aufrufe.append((name, time))
        return self

    async def execute(self) -> object:
        """Zählt die Ausführung und wirft einen konfigurierten Fehler."""
        self.reihenfolge.append("execute")
        self.execute_anzahl += 1
        if self.execute_fehler is not None:
            raise self.execute_fehler
        return []


class FakeRedisClient:
    """Benannte Client-Attrappe: liefert die Pipeline und merkt sich das transaction-Argument."""

    def __init__(self, execute_fehler: Exception | None = None) -> None:
        """Initialisiert den Client mit der Pipeline-Attrappe."""
        self.pipeline_objekt = FakeRedisPipeline(execute_fehler)
        self.transaction_argumente: list[bool] = []

    def pipeline(self, transaction: bool = True) -> FakeRedisPipeline:
        """Protokolliert das transaction-Argument und liefert die Pipeline."""
        self.transaction_argumente.append(transaction)
        return self.pipeline_objekt


def _baue_record(created_at: datetime) -> CalculationRecord:
    """Konstruiert einen gültigen Erfolgsdatensatz 12.5 + 4 = 16.5."""
    return CalculationRecord(
        calculation_id=UUID(UUID_BEISPIEL),
        operand_a="12.5",
        operator="+",
        operand_b="4",
        result="16.5",
        created_at=created_at,
    )


def _baue_record_aus_feldern(**felder: object) -> CalculationRecord:
    """Konstruiert den Datensatz aus beliebigen Feldern, auch unbekannten.

    Beispiel:
        >>> _baue_record_aus_feldern(operator="%")
        Traceback (most recent call last):
        pydantic_core._pydantic_core.ValidationError: ...
    """
    # Bewusst untypisierte Übergabe: Die Tests prüfen gerade ungültige Felder.
    return CalculationRecord(**cast("dict[str, Any]", felder))


def _pruefe_atomare_pipeline(client: FakeRedisClient, key: str) -> FakeRedisPipeline:
    """Prüft transaktionale Pipeline, Reihenfolge, Einmal-execute und TTL 60."""
    assert client.transaction_argumente == [True]
    pipeline = client.pipeline_objekt
    assert pipeline.reihenfolge == ["xadd", "expire", "execute"]
    assert pipeline.execute_anzahl == 1
    assert pipeline.expire_aufrufe == [(key, 60)]
    return pipeline


@pytest.mark.parametrize(
    ("created_at", "erwartet"),
    [
        (datetime(2026, 12, 9, 10, 0, 0), "2026-12-09T10:00:00Z"),
        (CREATED_AT_UTC, "2026-12-09T10:00:00Z"),
        (
            datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone(timedelta(hours=2))),
            "2026-12-09T10:00:00Z",
        ),
    ],
    ids=["naiv", "utc", "offset"],
)
async def test_publish_success_schreibt_exakte_felder(created_at: datetime, erwartet: str) -> None:
    """Erfolg: Key, MAXLEN 1, exakte Felder mit UTC-ISO-Z und EXPIRE 60."""
    record = _baue_record(created_at)
    client = FakeRedisClient()
    publisher = ResultStreamPublisher(client)
    await publisher.publish_success(record, TRACEPARENT)
    pipeline = _pruefe_atomare_pipeline(client, ERGEBNIS_KEY)
    assert len(pipeline.xadd_aufrufe) == 1
    name, fields, maxlen, approximate = pipeline.xadd_aufrufe[0]
    assert name == ERGEBNIS_KEY
    assert maxlen == 1
    assert approximate is False
    assert fields == {
        "status": "ok",
        "calculation_id": UUID_BEISPIEL,
        "operand_a": "12.5",
        "operator": "+",
        "operand_b": "4",
        "result": "16.5",
        "created_at": erwartet,
        "traceparent": TRACEPARENT,
    }


async def test_publish_error_schreibt_exakte_felder_ohne_calculation_id() -> None:
    """Fehler: status/error_code/detail/traceparent, kein calculation_id-Feld."""
    client = FakeRedisClient()
    publisher = ResultStreamPublisher(client)
    await publisher.publish_error(UUID(UUID_BEISPIEL), "Berechnung fehlgeschlagen", TRACEPARENT)
    pipeline = _pruefe_atomare_pipeline(client, ERGEBNIS_KEY)
    assert len(pipeline.xadd_aufrufe) == 1
    name, fields, maxlen, approximate = pipeline.xadd_aufrufe[0]
    assert name == ERGEBNIS_KEY
    assert maxlen == 1
    assert approximate is False
    assert fields == {
        "status": "error",
        "error_code": "INTERNAL_ERROR",
        "detail": "Berechnung fehlgeschlagen",
        "traceparent": TRACEPARENT,
    }
    assert "calculation_id" not in fields


async def test_publish_success_execute_fehler_propagiert() -> None:
    """Ein ConnectionError aus execute() wird beim Erfolg nicht verschluckt."""
    client = FakeRedisClient(execute_fehler=ConnectionError("Redis nicht erreichbar"))
    publisher = ResultStreamPublisher(client)
    with pytest.raises(ConnectionError, match="Redis nicht erreichbar"):
        await publisher.publish_success(_baue_record(CREATED_AT_UTC), TRACEPARENT)


async def test_publish_error_execute_fehler_propagiert() -> None:
    """Ein ConnectionError aus execute() wird beim Fehler nicht verschluckt."""
    client = FakeRedisClient(execute_fehler=ConnectionError("Redis nicht erreichbar"))
    publisher = ResultStreamPublisher(client)
    with pytest.raises(ConnectionError, match="Redis nicht erreichbar"):
        await publisher.publish_error(UUID(UUID_BEISPIEL), "Berechnung fehlgeschlagen", TRACEPARENT)


def test_calculation_record_gueltige_konstruktion() -> None:
    """Gültige Felder werden zu UUID, Operator und datetime normalisiert."""
    record = _baue_record(CREATED_AT_UTC)
    assert isinstance(record.calculation_id, UUID)
    assert record.calculation_id == UUID(UUID_BEISPIEL)
    assert record.operator == "+"
    assert record.operand_a == "12.5"
    assert record.operand_b == "4"
    assert record.result == "16.5"
    assert isinstance(record.created_at, datetime)
    assert record.created_at == CREATED_AT_UTC


def test_calculation_record_ist_frozen() -> None:
    """Das Modell ist frozen: Eine Feldzuweisung wirft ValidationError."""
    record = _baue_record(CREATED_AT_UTC)
    with pytest.raises(ValidationError):
        record.result = "1"


def test_calculation_record_zusatzfeld_wird_abgelehnt() -> None:
    """Unbekannte Felder (extra='forbid') werfen ValidationError."""
    with pytest.raises(ValidationError):
        _baue_record_aus_feldern(
            calculation_id=UUID_BEISPIEL,
            operand_a="12.5",
            operator="+",
            operand_b="4",
            result="16.5",
            created_at=CREATED_AT_UTC,
            foo="bar",
        )


def test_calculation_record_ungueltiger_operator() -> None:
    """Nur +, -, *, / sind erlaubt; alles andere wirft ValidationError."""
    with pytest.raises(ValidationError):
        _baue_record_aus_feldern(
            calculation_id=UUID_BEISPIEL,
            operand_a="12.5",
            operator="%",
            operand_b="4",
            result="16.5",
            created_at=CREATED_AT_UTC,
        )
