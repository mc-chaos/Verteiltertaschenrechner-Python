#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_recent_records.py
# Testing: pytest tests/unit/test_frontend_recent_records.py
# Frameworks: ruff, pytest

"""Unit-Tests für die Historien-Leseregel des Frontend-BFF (TASK-61).

Geprüft werden die Rollen-Aufrufe (user: list_recent_for_owner(str(id), 10),
admin: list_recent_union(10, 30)), die Umwandlung in öffentliche Records ohne
owner_sub/status und die Sichtbarkeit im Einzelabruf (Eigentümer immer, fremde
done/error nur admin, fremde timeout nie, unbekannt None).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

import pytest

from services.frontend.recent_records import StoredCalculation, get, history
from services.frontend.schemas import Record
from tests.unit.frontend_calc_fakes import (
    CREATED_AT_WERT,
    EIGEN_ZEILE,
    FREMD_ERROR_ZEILE,
    FREMD_TIMEOUT_ZEILE,
    FREMD_ZEILE,
    UUID_BEISPIEL,
    UUID_FREMD,
    UUID_TIMEOUT,
    FakeRecentCalculations,
)

OEFFENTLICHE_FELDER: Final[set[str]] = {
    "calculation_id",
    "operand_a",
    "operator",
    "operand_b",
    "result",
    "created_at",
}
EIGEN_RECORD: Final[Record] = Record(
    calculation_id=UUID_BEISPIEL,
    operand_a="12.5",
    operator="+",
    operand_b="4",
    result="16.5",
    created_at=CREATED_AT_WERT,
)


async def test_history_user_liest_zehn_eigene_eintraege() -> None:
    """user ruft list_recent_for_owner(str(user_id), 10) und sieht nur Eigene."""
    reader = FakeRecentCalculations(zeilen=[EIGEN_ZEILE, FREMD_ZEILE])
    eintraege = await history(reader, 2, False)
    assert reader.owner_aufrufe == [("2", 10)]
    assert reader.union_aufrufe == []
    assert eintraege == [EIGEN_RECORD]


async def test_history_admin_liest_union_10_je_30() -> None:
    """admin ruft list_recent_union(10, 30) und sieht die Union."""
    reader = FakeRecentCalculations(zeilen=[EIGEN_ZEILE, FREMD_ZEILE])
    eintraege = await history(reader, 1, True)
    assert reader.union_aufrufe == [(10, 30)]
    assert reader.owner_aufrufe == []
    assert [eintrag.calculation_id for eintrag in eintraege] == [UUID_BEISPIEL, UUID_FREMD]


async def test_history_records_ohne_owner_sub_und_status() -> None:
    """Die öffentlichen Records enthalten weder owner_sub noch status."""
    reader = FakeRecentCalculations(zeilen=[EIGEN_ZEILE])
    eintraege = await history(reader, 2, False)
    assert len(eintraege) == 1
    assert isinstance(eintraege[0], Record)
    assert set(eintraege[0].model_dump()) == OEFFENTLICHE_FELDER


@pytest.mark.parametrize("status", ["done", "error", "timeout"], ids=["done", "error", "timeout"])
async def test_get_eigentuemer_sieht_eigenen_eintrag_immer(status: str) -> None:
    """Der Eigentümer liest seinen Eintrag unabhängig vom Status."""
    zeile = EIGEN_ZEILE if status == "done" else _eigene_zeile_mit_status(status)
    reader = FakeRecentCalculations(einzel={UUID_BEISPIEL: zeile})
    eintrag = await get(reader, UUID_BEISPIEL, 2, False)
    assert reader.fetch_aufrufe == [UUID_BEISPIEL]
    assert eintrag is not None
    assert eintrag.calculation_id == UUID_BEISPIEL
    assert set(eintrag.model_dump()) == OEFFENTLICHE_FELDER


def _eigene_zeile_mit_status(status: str) -> StoredCalculation:
    """Baut die eigene Zeile mit abweichendem Status für die Sichtbarkeitstests."""
    return replace(EIGEN_ZEILE, status=status)


@pytest.mark.parametrize("status", ["done", "error"], ids=["done", "error"])
async def test_get_fremder_eintrag_nur_fuer_admin(status: str) -> None:
    """Fremde done/error-Einträge sind für user unsichtbar, für admin sichtbar."""
    zeile = FREMD_ZEILE if status == "done" else FREMD_ERROR_ZEILE
    reader = FakeRecentCalculations(einzel={UUID_FREMD: zeile})
    assert await get(reader, UUID_FREMD, 2, False) is None
    eintrag = await get(reader, UUID_FREMD, 1, True)
    assert eintrag is not None
    assert eintrag.calculation_id == UUID_FREMD


async def test_get_fremder_timeout_auch_fuer_admin_unsichtbar() -> None:
    """Fremde timeout-Einträge bleiben auch für admin verborgen."""
    reader = FakeRecentCalculations(einzel={UUID_TIMEOUT: FREMD_TIMEOUT_ZEILE})
    assert await get(reader, UUID_TIMEOUT, 1, True) is None
    assert await get(reader, UUID_TIMEOUT, 2, False) is None


async def test_get_unbekannte_id_liefert_none() -> None:
    """Eine unbekannte ID (None des Readers) liefert None."""
    reader = FakeRecentCalculations()
    assert await get(reader, UUID_FREMD, 1, True) is None
    assert reader.fetch_aufrufe == [UUID_FREMD]


async def test_get_owner_sub_wird_als_string_verglichen() -> None:
    """Die int-Nutzer-ID trifft auf owner_sub als String ('2')."""
    reader = FakeRecentCalculations(einzel={UUID_BEISPIEL: EIGEN_ZEILE})
    eintrag = await get(reader, UUID_BEISPIEL, 2, False)
    assert eintrag == EIGEN_RECORD
