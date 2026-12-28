#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_frontend_calculation_api.py
# Testing: pytest tests/unit/test_frontend_calculation_api.py
# Frameworks: ruff, pytest, fastapi, httpx, pyjwt

"""Unit-Tests für POST /api/calculate des Frontend-BFF (TASK-61).

Geprüft werden Session/CSRF, Body-Validierung, der Erfolgsfluss (UUID-Korrelation
über gRPC und Redis, Backend-Token-Claims, ISO-Z-Zeitstempel) und die
Fehlerabbildung (422, 503 mit Retry-After, 502, 504) ohne interne Details.
Alle Abhängigkeiten sind benannte Fakes; der HTTP-Verkehr läuft über
ASGITransport ohne Netz.
"""

from __future__ import annotations

from typing import Final, cast
from uuid import UUID

import jwt
import pytest

from services.frontend.auth.sessions import SessionIdentity
from services.frontend.auth_api import CSRF_INVALID_DETAIL, NOT_AUTHENTICATED_DETAIL
from services.frontend.grpc_client import (
    BackendGrpcProtocolError,
    BackendGrpcTimeoutError,
    BackendGrpcUnavailableError,
    BackendGrpcValidationError,
)
from services.frontend.mq_reader import ResultStreamError, ResultStreamTimeoutError
from tests.unit.frontend_calc_fakes import (
    ADMIN_IDENT,
    CALC_BODY,
    CREATED_AT_WERT,
    CSRF_KOPF,
    ERROR_ERGEBNIS,
    USER_IDENT,
    BerechnungsUmgebung,
    FakeBackendGrpc,
    FakeResultStream,
    app_ohne_dienst,
    client_fuer,
)

VALIDIERUNGS_DETAIL: Final[str] = "Division durch null ist nicht erlaubt."
ERWARTETE_ANTWORT: Final[dict[str, str]] = {
    "operand_a": "12.5",
    "operator": "+",
    "operand_b": "4",
    "result": "16.5",
    "created_at": CREATED_AT_WERT,
}


async def test_calculate_ohne_session_401() -> None:
    """Ohne Session antwortet die Berechnung mit 401 und Challenge."""
    umg = BerechnungsUmgebung(identitaet=None)
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY)
    assert antwort.status_code == 401
    assert antwort.json() == {"detail": NOT_AUTHENTICATED_DETAIL}
    assert antwort.headers["www-authenticate"] == "Session"
    assert umg.grpc.aufrufe == []


@pytest.mark.parametrize("kopf", [{}, {"X-CSRF-Token": "falsch"}], ids=["fehlt", "falsch"])
async def test_calculate_ohne_gueltiges_csrf_403(kopf: dict[str, str]) -> None:
    """Mit gültiger Session aber fehlendem/falschem CSRF liefert die API 403."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=kopf)
    assert antwort.status_code == 403
    assert antwort.json() == {"detail": CSRF_INVALID_DETAIL}
    assert umg.grpc.aufrufe == []


async def test_calculate_extra_feld_im_body_422() -> None:
    """Ein unbekanntes Feld im Body wird mit 422 abgewiesen."""
    umg = BerechnungsUmgebung()
    async with umg.client as client:
        antwort = await client.post(
            "/api/calculate", json={**CALC_BODY, "extra": "x"}, headers=CSRF_KOPF
        )
    assert antwort.status_code == 422
    assert umg.grpc.aufrufe == []


@pytest.mark.parametrize(
    ("identitaet", "sub", "name", "rolle"),
    [(USER_IDENT, "2", "user1", "user"), (ADMIN_IDENT, "1", "admin", "admin")],
    ids=["user", "admin"],
)
async def test_calculate_erfolg_200_mit_token_und_id_korrelation(
    identitaet: SessionIdentity, sub: str, name: str, rolle: str
) -> None:
    """Erfolg liefert das Stream-Ergebnis; gRPC/Redis teilen sich eine UUID."""
    umg = BerechnungsUmgebung(identitaet=identitaet)
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 200
    assert len(umg.grpc.aufrufe) == 1
    submit = umg.grpc.aufrufe[0]
    calculation_id = submit.calculation_id
    assert str(UUID(calculation_id)) == calculation_id
    assert submit.operand_a == "12.5"
    assert submit.operator == "+"
    assert submit.operand_b == "4"
    assert umg.reader.aufrufe == [(calculation_id, 5000)]
    assert antwort.json() == {"calculation_id": calculation_id, **ERWARTETE_ANTWORT}
    assert antwort.json()["created_at"].endswith("Z")
    assert len(umg.issuer.tokens) == 1
    jwt_wert = umg.issuer.tokens[0]
    assert submit.authorization == "Bearer " + jwt_wert
    claims = cast("dict[str, object]", jwt.decode(jwt_wert, options={"verify_signature": False}))
    assert claims["iss"] == "http://frontend:8000"
    assert claims["aud"] == "backend"
    assert claims["sub"] == sub
    assert claims["name"] == name
    assert claims["role"] == rolle
    assert claims["typ"] == "at+jwt"
    assert umg.issuer.issue_aufrufe == [
        {"subject": sub, "name": name, "role": rolle, "audience": "backend", "scope": None}
    ]
    assert umg.issuer.verify_access_token(jwt_wert, audience="backend")["sub"] == sub


async def test_calculate_backend_validierungsfehler_422() -> None:
    """INVALID_ARGUMENT des Backends wird 422 mit deutscher detail-Meldung."""
    umg = BerechnungsUmgebung(
        grpc=FakeBackendGrpc(fehler=BackendGrpcValidationError(VALIDIERUNGS_DETAIL))
    )
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 422
    assert antwort.json() == {"detail": VALIDIERUNGS_DETAIL}
    assert umg.reader.aufrufe == []


async def test_calculate_backend_ueberlast_503_mit_retry_after() -> None:
    """UNAVAILABLE wird 503 mit dem Retry-After des Fehlers."""
    umg = BerechnungsUmgebung(grpc=FakeBackendGrpc(fehler=BackendGrpcUnavailableError(4)))
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 503
    assert antwort.headers["retry-after"] == "4"
    assert umg.reader.aufrufe == []


async def test_calculate_backend_timeout_503() -> None:
    """DEADLINE_EXCEEDED wird 503 mit Retry-After."""
    umg = BerechnungsUmgebung(grpc=FakeBackendGrpc(fehler=BackendGrpcTimeoutError(5)))
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 503
    assert antwort.headers["retry-after"] == "5"


async def test_calculate_protokollfehler_502_ohne_interne_details() -> None:
    """Protokollfehler werden 502; die interne Meldung erscheint nicht im Body."""
    umg = BerechnungsUmgebung(
        grpc=FakeBackendGrpc(fehler=BackendGrpcProtocolError("intern-kaputt"))
    )
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 502
    assert "intern-kaputt" not in antwort.text
    assert cast("dict[str, object]", antwort.json())["detail"] != ""


async def test_calculate_stream_error_event_502() -> None:
    """Ein Fehler-Event im Stream wird 502 ohne interne Felder."""
    umg = BerechnungsUmgebung(reader=FakeResultStream(ergebnis=ERROR_ERGEBNIS))
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 502
    assert "INTERNAL_ERROR" not in antwort.text
    assert cast("dict[str, object]", antwort.json())["detail"] != ""


async def test_calculate_stream_timeout_504() -> None:
    """Bleibt das Ergebnis aus, antwortet die API mit 504."""
    umg = BerechnungsUmgebung(reader=FakeResultStream(fehler=ResultStreamTimeoutError()))
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 504


async def test_calculate_stream_fehler_502_ohne_interne_details() -> None:
    """Ein Redis-Lesefehler wird 502; die interne Meldung erscheint nicht."""
    umg = BerechnungsUmgebung(reader=FakeResultStream(fehler=ResultStreamError("redis-kaputt")))
    async with umg.client as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code == 502
    assert "redis-kaputt" not in antwort.text


@pytest.mark.parametrize(
    ("dienst", "erlaubt"),
    [("grpc_client", {502, 503}), ("result_reader", {502, 503, 504})],
    ids=["ohne-grpc", "ohne-reader"],
)
async def test_calculate_fehlender_dienst_kein_500(dienst: str, erlaubt: set[int]) -> None:
    """Ohne injizierten gRPC-Client oder Redis-Leser antwortet die API kontrolliert."""
    async with client_fuer(app_ohne_dienst(dienst)) as client:
        antwort = await client.post("/api/calculate", json=CALC_BODY, headers=CSRF_KOPF)
    assert antwort.status_code in erlaubt
    assert antwort.status_code != 500
