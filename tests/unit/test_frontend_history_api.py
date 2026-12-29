#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_history_api.py
# Testing: pytest tests/unit/test_frontend_history_api.py
# Frameworks: ruff, pytest, fastapi, httpx

"""Unit-Tests für GET /api/history und GET /api/results/{id} (TASK-61).

Geprüft werden die Rollen-Leseregeln über die API (user: eigene zehn, admin:
Union 10/30), öffentliche Felder ohne owner_sub/status, die Sichtbarkeit im
Einzelabruf und der einheitliche 404-Body für fremde, unbekannte und verborgene
Einträge. Alles über benannte Fakes und ASGITransport ohne Netz.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final, cast

import pytest

from services.frontend.auth_api import NOT_AUTHENTICATED_DETAIL
from services.frontend.recent_records import StoredCalculation
from tests.unit.frontend_calc_fakes import (
    ADMIN_IDENT,
    CREATED_AT_WERT,
    EIGEN_ZEILE,
    FREMD_ERROR_ZEILE,
    FREMD_TIMEOUT_ZEILE,
    FREMD_ZEILE,
    UUID_BEISPIEL,
    UUID_FREMD,
    UUID_TIMEOUT,
    BerechnungsUmgebung,
    FakeRecentCalculations,
    app_ohne_dienst,
    client_fuer,
)

EIGEN_DICT: Final[dict[str, str]] = {
    "calculation_id": UUID_BEISPIEL,
    "operand_a": "12.5",
    "operator": "+",
    "operand_b": "4",
    "result": "16.5",
    "created_at": CREATED_AT_WERT,
}
OEFFENTLICHE_FELDER: Final[set[str]] = set(EIGEN_DICT)


async def test_history_ohne_session_401() -> None:
    """Ohne Session antwortet die Historie mit 401 und Challenge."""
    umg = BerechnungsUmgebung(identitaet=None)
    async with umg.client as client:
        antwort = await client.get("/api/history")
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": NOT_AUTHENTICATED_DETAIL}
    assert antwort.headers["www-authenticate"] == "Session"


async def test_history_user_nutzt_owner_leser_und_oeffentliche_felder() -> None:
    """user liest die eigenen zehn Einträge; die Antwort enthält nur öffentliche Felder."""
    umg = BerechnungsUmgebung(recent=FakeRecentCalculations(zeilen=[EIGEN_ZEILE, FREMD_ZEILE]))
    async with umg.client as client:
        antwort = await client.get("/api/history")
    assert antwort.status_code == 200
    assert umg.recent.owner_aufrufe == [("2", 10)]
    assert umg.recent.union_aufrufe == []
    body = cast("dict[str, object]", antwort.json())
    assert body == {"items": [EIGEN_DICT]}
    eintraege = cast("list[dict[str, object]]", body["items"])
    for eintrag in eintraege:
        assert set(eintrag) == OEFFENTLICHE_FELDER


async def test_history_admin_nutzt_union_leser() -> None:
    """admin liest die Union (10 je Eigentümer, maximal 30)."""
    umg = BerechnungsUmgebung(
        identitaet=ADMIN_IDENT, recent=FakeRecentCalculations(zeilen=[EIGEN_ZEILE, FREMD_ZEILE])
    )
    async with umg.client as client:
        antwort = await client.get("/api/history")
    assert antwort.status_code == 200
    assert umg.recent.union_aufrufe == [(10, 30)]
    assert umg.recent.owner_aufrufe == []
    body = cast("dict[str, object]", antwort.json())
    eintraege = cast("list[dict[str, object]]", body["items"])
    assert [eintrag["calculation_id"] for eintrag in eintraege] == [UUID_BEISPIEL, UUID_FREMD]
    for eintrag in eintraege:
        assert set(eintrag) == OEFFENTLICHE_FELDER


async def test_history_reader_fehler_502_ohne_interne_details() -> None:
    """Ein Leserfehler wird 502; die interne Meldung erscheint nicht im Body."""
    umg = BerechnungsUmgebung(recent=FakeRecentCalculations(fehler=RuntimeError("db-kaputt")))
    async with umg.client as client:
        antwort = await client.get("/api/history")
    assert antwort.status_code == 502
    assert "db-kaputt" not in antwort.text


async def test_history_ohne_recent_dienst_502() -> None:
    """Ohne injizierten Historien-Leser antwortet die Historie mit 502."""
    async with client_fuer(app_ohne_dienst("recent_reader")) as client:
        antwort = await client.get("/api/history")
    assert antwort.status_code == 502


async def test_result_ohne_session_401() -> None:
    """Ohne Session antwortet der Einzelabruf mit 401."""
    umg = BerechnungsUmgebung(identitaet=None)
    async with umg.client as client:
        antwort = await client.get(f"/api/results/{UUID_BEISPIEL}")
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": NOT_AUTHENTICATED_DETAIL}


async def test_result_ungueltige_uuid_422() -> None:
    """Eine ungültige UUID im Pfad wird mit 422 abgewiesen."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.get("/api/results/keine-uuid")
    assert antwort.status_code == 422
    assert umg.recent.fetch_aufrufe == []


@pytest.mark.parametrize("status", ["done", "error", "timeout"], ids=["done", "error", "timeout"])
async def test_result_eigener_eintrag_immer_200(status: str) -> None:
    """Der Eigentümer liest seinen Eintrag unabhängig vom Status."""
    zeile = replace(EIGEN_ZEILE, status=status)
    umg = BerechnungsUmgebung(recent=FakeRecentCalculations(einzel={UUID_BEISPIEL: zeile}))
    async with umg.client as client:
        antwort = await client.get(f"/api/results/{UUID_BEISPIEL}")
    assert antwort.status_code == 200
    assert antwort.json() == EIGEN_DICT
    assert umg.recent.fetch_aufrufe == [UUID_BEISPIEL]


async def test_result_fremd_unbekannt_verborgen_antwortet_identisch_404() -> None:
    """Fremde, unbekannte und verborgene Einträge liefern denselben 404-Body."""
    fremd = BerechnungsUmgebung(recent=FakeRecentCalculations(einzel={UUID_FREMD: FREMD_ZEILE}))
    async with fremd.client as client:
        antwort_fremd = await client.get(f"/api/results/{UUID_FREMD}")
    unbekannt = BerechnungsUmgebung(recent=FakeRecentCalculations())
    async with unbekannt.client as client:
        antwort_unbekannt = await client.get(f"/api/results/{UUID_FREMD}")
    verborgen = BerechnungsUmgebung(
        identitaet=ADMIN_IDENT,
        recent=FakeRecentCalculations(einzel={UUID_TIMEOUT: FREMD_TIMEOUT_ZEILE}),
    )
    async with verborgen.client as client:
        antwort_verborgen = await client.get(f"/api/results/{UUID_TIMEOUT}")
    assert antwort_fremd.status_code == 404
    assert antwort_unbekannt.status_code == 404
    assert antwort_verborgen.status_code == 404
    body_fremd = cast("dict[str, object]", antwort_fremd.json())
    assert body_fremd == cast("dict[str, object]", antwort_unbekannt.json())
    assert body_fremd == cast("dict[str, object]", antwort_verborgen.json())
    assert "detail" in body_fremd


@pytest.mark.parametrize(
    "zeile", [FREMD_ZEILE, FREMD_ERROR_ZEILE], ids=["fremd-done", "fremd-error"]
)
async def test_result_fremd_done_error_fuer_admin_200(zeile: StoredCalculation) -> None:
    """Fremde done/error-Einträge sind für admin sichtbar."""
    umg = BerechnungsUmgebung(
        identitaet=ADMIN_IDENT, recent=FakeRecentCalculations(einzel={zeile.calculation_id: zeile})
    )
    async with umg.client as client:
        antwort = await client.get(f"/api/results/{zeile.calculation_id}")
    assert antwort.status_code == 200
    body = cast("dict[str, object]", antwort.json())
    assert set(body) == OEFFENTLICHE_FELDER
    assert body["calculation_id"] == zeile.calculation_id


async def test_result_reader_fehler_502() -> None:
    """Ein Leserfehler beim Einzelabruf wird 502."""
    umg = BerechnungsUmgebung(recent=FakeRecentCalculations(fehler=RuntimeError("db-kaputt")))
    async with umg.client as client:
        antwort = await client.get(f"/api/results/{UUID_BEISPIEL}")
    assert antwort.status_code == 502
    assert "db-kaputt" not in antwort.text
