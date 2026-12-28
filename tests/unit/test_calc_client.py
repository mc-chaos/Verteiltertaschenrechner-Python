#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_calc_client.py
# Testing: pytest tests/unit/test_calc_client.py
# Frameworks: ruff, pytest

"""Unit-Tests für den Backend-Dispatch (TASK-55): Weiterleitung, Retry, Timeouts und Konfiguration."""

import asyncio
import dataclasses
import json
import time
from collections.abc import Sequence
from typing import Final

import httpx
import pytest

from services.backend.calc_client import CalculationUnavailableError, HttpCalculationClient
from services.backend.config import CalcDispatchSettings
from services.shared.decimal_math import Operator

STANDARD_ENDPUNKTE: Final[dict[Operator, str]] = {
    "+": "http://calc-add:8002/compute",
    "-": "http://calc-sub:8002/compute",
    "*": "http://calc-mul:8002/compute",
    "/": "http://calc-div:8002/compute",
}
URL_VARIABLEN: Final[dict[Operator, str]] = {
    "+": "CALC_SERVICE_ADD_URL",
    "-": "CALC_SERVICE_SUB_URL",
    "*": "CALC_SERVICE_MUL_URL",
    "/": "CALC_SERVICE_DIV_URL",
}
PHASEN_TIMEOUT: Final = {"connect": 0.4, "read": 0.8, "write": 0.8, "pool": 0.4}
ATTEMPTS_FEHLER: Final = "CALC_CLIENT_MAX_ATTEMPTS muss eine Ganzzahl von 1 bis 3 sein."
OPERAND_FEHLER: Final = (
    "operand_a und operand_b müssen endliche Dezimalzahlen mit höchstens 10 "
    "Nachkommastellen im Bereich [-1e12, 1e12] sein."
)
DIVISION_FEHLER: Final = "Division durch Null ist nicht erlaubt."
JSON_FEHLER: Final = "Der Request-Body ist kein gültiges JSON."
HARTE_GRENZE: Final = 1.2


class Verzoegerung:
    """Skript-Eintrag der Attrappe: wartet ``sekunden`` und liefert dann ``antwort``."""

    def __init__(self, sekunden: float, antwort: httpx.Response) -> None:
        """Initialisiert den Warte-Eintrag mit Dauer und Zielantwort."""
        self.sekunden = sekunden
        self.antwort = antwort


class CalcopsAttrappe:
    """Benannte HTTP-Attrappe der calcops-Services mit Request-Protokoll und Antwort-Skript.

    Je Aufruf wird der nächste Skript-Eintrag abgearbeitet; ist das Skript kürzer
    als die Aufrufzahl, wird der letzte Eintrag wiederholt. Exception-Einträge
    werden als Transportfehler ausgelöst, ``Verzoegerung``-Einträge warten vor
    der Antwort. Die Aufrufzeiten erlauben die Messung der Backoff-Abstände.
    """

    def __init__(self, skript: Sequence[httpx.Response | Exception | Verzoegerung]) -> None:
        """Initialisiert die Attrappe mit einem nicht leeren Antwort-Skript."""
        self.skript = skript
        self.requests: list[httpx.Request] = []
        self.aufrufzeiten: list[float] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        """Protokolliert den Request und antwortet gemäß Skript."""
        self.requests.append(request)
        self.aufrufzeiten.append(time.monotonic())
        eintrag = self.skript[min(len(self.requests) - 1, len(self.skript) - 1)]
        if isinstance(eintrag, Exception):
            raise eintrag
        if isinstance(eintrag, Verzoegerung):
            await asyncio.sleep(eintrag.sekunden)
            return eintrag.antwort
        return eintrag


def _ok_antwort(ergebnis: str) -> httpx.Response:
    """Baut eine 200-Antwort mit dem formatierten Ergebnis-String."""
    return httpx.Response(200, json={"result": ergebnis})


def _fehler_antwort(status: int, code: str, detail: str) -> httpx.Response:
    """Baut eine calcops-Fehlerhülle mit Status, Code und deutscher Meldung."""
    return httpx.Response(status, json={"error": {"code": code, "detail": detail}})


def _transport_client(attrappe: CalcopsAttrappe) -> httpx.AsyncClient:
    """Erzeugt einen AsyncClient, der alle Requests an die Attrappe leitet (kein Netzwerk)."""
    return httpx.AsyncClient(transport=httpx.MockTransport(attrappe), base_url="http://testserver")


def _saubere_umgebung(monkeypatch: pytest.MonkeyPatch) -> None:
    """Entfernt alle Dispatch-Variablen, damit Defaults prüfbar sind."""
    for variable in [*URL_VARIABLEN.values(), "CALC_CLIENT_MAX_ATTEMPTS"]:
        monkeypatch.delenv(variable, raising=False)


async def _backoffs_bei_dauerhaftem_503() -> tuple[float, float]:
    """Führt drei 503-Versuche aus und liefert die gemessenen Backoff-Abstände.

    Die Abstände werden aus den Aufrufzeiten der Attrappe gemessen, damit der
    Test unabhängig davon bleibt, wie die Implementierung den Backoff erzeugt.
    """
    attrappe = CalcopsAttrappe([httpx.Response(503)])
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=3)
        with pytest.raises(CalculationUnavailableError):
            await dispatch.compute("+", "12.5", "4")
    assert len(attrappe.requests) == 3
    return (
        attrappe.aufrufzeiten[1] - attrappe.aufrufzeiten[0],
        attrappe.aufrufzeiten[2] - attrappe.aufrufzeiten[1],
    )


@pytest.mark.parametrize(
    ("operator", "expected"),
    [("+", "16.5"), ("-", "8.5"), ("*", "50"), ("/", "3.125")],
)
async def test_compute_leitet_je_operator_weiter(operator: Operator, expected: str) -> None:
    """POST an den Operator-Endpunkt mit exaktem JSON-Body liefert den Ergebnis-String."""
    attrappe = CalcopsAttrappe([_ok_antwort(expected)])
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=3)
        ergebnis = await dispatch.compute(operator, "12.5", "4")
    assert ergebnis == expected
    assert len(attrappe.requests) == 1
    request = attrappe.requests[0]
    assert request.method == "POST"
    assert str(request.url) == STANDARD_ENDPUNKTE[operator]
    body: object = json.loads(request.content)
    assert body == {"operand_a": "12.5", "operand_b": "4"}


async def test_compute_setzt_phasen_timeouts() -> None:
    """Jeder Versuch trägt die Phasen-Timeouts Connect/Pool 0,4 s und Read/Write 0,8 s."""
    attrappe = CalcopsAttrappe([_ok_antwort("16.5")])
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=3)
        await dispatch.compute("+", "12.5", "4")
    timeout: object = attrappe.requests[0].extensions["timeout"]
    assert timeout == PHASEN_TIMEOUT


async def test_retry_nach_transportfehler() -> None:
    """Ein ConnectError im ersten Versuch wird wiederholt; der zweite liefert das Ergebnis."""
    attrappe = CalcopsAttrappe(
        [httpx.ConnectError("Verbindung fehlgeschlagen"), _ok_antwort("16.5")]
    )
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=3)
        ergebnis = await dispatch.compute("+", "12.5", "4")
    assert ergebnis == "16.5"
    assert len(attrappe.requests) == 2


async def test_retry_nach_5xx() -> None:
    """Eine 503-Antwort im ersten Versuch wird wiederholt; der zweite liefert das Ergebnis."""
    attrappe = CalcopsAttrappe([httpx.Response(503), _ok_antwort("16.5")])
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=3)
        ergebnis = await dispatch.compute("+", "12.5", "4")
    assert ergebnis == "16.5"
    assert len(attrappe.requests) == 2


async def test_backoff_werte_bei_erschoepften_versuchen() -> None:
    """Dauerhaftes 5xx führt zu drei Versuchen mit Backoffs 150 ms und 400 ms."""
    backoff_eins, backoff_zwei = await _backoffs_bei_dauerhaftem_503()
    assert 0.14 <= backoff_eins < 0.35
    assert 0.38 <= backoff_zwei < 0.8


async def test_zeitbudget_unter_4_5_sekunden() -> None:
    """Drei Versuche à 1,2 s plus gemessene Backoffs bleiben unter dem Budget von 4,5 s."""
    backoff_eins, backoff_zwei = await _backoffs_bei_dauerhaftem_503()
    budget = 3 * HARTE_GRENZE + backoff_eins + backoff_zwei
    assert budget < 4.5


@pytest.mark.parametrize(
    ("status", "code", "detail"),
    [
        (422, "INVALID_INPUT", OPERAND_FEHLER),
        (422, "DIVISION_BY_ZERO", DIVISION_FEHLER),
        (400, "INVALID_INPUT", JSON_FEHLER),
    ],
)
async def test_kein_retry_bei_4xx(status: int, code: str, detail: str) -> None:
    """Eine 4xx-Antwort wird nicht wiederholt und als CalculationUnavailableError abgebildet."""
    attrappe = CalcopsAttrappe([_fehler_antwort(status, code, detail)])
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=3)
        with pytest.raises(CalculationUnavailableError):
            await dispatch.compute("+", "12.5", "4")
    assert len(attrappe.requests) == 1


async def test_zeitueberschreitung_nach_harter_grenze() -> None:
    """Ein langsamer Service wird nach 1,2 s abgebrochen und als Fehler abgebildet."""
    attrappe = CalcopsAttrappe([Verzoegerung(2.0, _ok_antwort("16.5"))])
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=1)
        start = time.monotonic()
        with pytest.raises(CalculationUnavailableError):
            await dispatch.compute("+", "12.5", "4")
        dauer = time.monotonic() - start
    assert len(attrappe.requests) == 1
    assert 1.0 <= dauer < 1.8


async def test_retry_nach_zeitueberschreitung() -> None:
    """Timeout im ersten Versuch, Erfolg im zweiten: das Ergebnis wird wiederholt geholt."""
    attrappe = CalcopsAttrappe([Verzoegerung(2.0, _ok_antwort("16.5")), _ok_antwort("16.5")])
    async with _transport_client(attrappe) as http:
        dispatch = HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=2)
        start = time.monotonic()
        ergebnis = await dispatch.compute("+", "12.5", "4")
        dauer = time.monotonic() - start
    assert ergebnis == "16.5"
    assert len(attrappe.requests) == 2
    assert 1.1 <= dauer < 1.9


@pytest.mark.parametrize("max_attempts", [0, 4])
async def test_client_lehnt_unerlaubte_versuchszahl_ab(max_attempts: int) -> None:
    """max_attempts außerhalb von 1 bis 3 wird bereits im Konstruktor abgelehnt."""
    attrappe = CalcopsAttrappe([_ok_antwort("16.5")])
    async with _transport_client(attrappe) as http:
        with pytest.raises(ValueError):
            HttpCalculationClient(http, STANDARD_ENDPUNKTE, max_attempts=max_attempts)


def test_from_env_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne Variablen gelten die Standard-Endpunkte und drei Versuche."""
    _saubere_umgebung(monkeypatch)
    settings = CalcDispatchSettings.from_env()
    assert settings.endpoints == STANDARD_ENDPUNKTE
    assert settings.max_attempts == 3


@pytest.mark.parametrize("max_attempts", ["1", "2", "3"])
def test_from_env_overrides(monkeypatch: pytest.MonkeyPatch, max_attempts: str) -> None:
    """Alle vier URLs und CALC_CLIENT_MAX_ATTEMPTS werden aus der Umgebung übernommen."""
    _saubere_umgebung(monkeypatch)
    override: dict[Operator, str] = {
        "+": "http://custom-add:9000/compute",
        "-": "http://custom-sub:9000/compute",
        "*": "http://custom-mul:9000/compute",
        "/": "http://custom-div:9000/compute",
    }
    for operator, variable in URL_VARIABLEN.items():
        monkeypatch.setenv(variable, override[operator])
    monkeypatch.setenv("CALC_CLIENT_MAX_ATTEMPTS", max_attempts)
    settings = CalcDispatchSettings.from_env()
    assert settings.endpoints == override
    assert settings.max_attempts == int(max_attempts)


@pytest.mark.parametrize("operator", ["+", "-", "*", "/"])
def test_from_env_einzelne_url_ueberschreibbar(
    monkeypatch: pytest.MonkeyPatch, operator: Operator
) -> None:
    """Jede CALC_SERVICE-Variable ist einzeln überschreibbar; die anderen bleiben Default."""
    _saubere_umgebung(monkeypatch)
    monkeypatch.setenv(URL_VARIABLEN[operator], "http://einzeln:9000/compute")
    settings = CalcDispatchSettings.from_env()
    erwartet = {**STANDARD_ENDPUNKTE, operator: "http://einzeln:9000/compute"}
    assert settings.endpoints == erwartet


@pytest.mark.parametrize("wert", ["abc", "0", "4", ""])
def test_from_env_ungueltige_max_attempts(monkeypatch: pytest.MonkeyPatch, wert: str) -> None:
    """Ungültige Versuchszahlen brechen mit der exakten deutschen Meldung ab."""
    _saubere_umgebung(monkeypatch)
    monkeypatch.setenv("CALC_CLIENT_MAX_ATTEMPTS", wert)
    with pytest.raises(ValueError) as excinfo:
        CalcDispatchSettings.from_env()
    assert str(excinfo.value) == ATTEMPTS_FEHLER


def test_settings_sind_frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    """CalcDispatchSettings ist eine unveränderliche Dataclass."""
    _saubere_umgebung(monkeypatch)
    settings = CalcDispatchSettings.from_env()
    assert dataclasses.is_dataclass(settings)
    with pytest.raises(dataclasses.FrozenInstanceError):
        # Direkte Zuweisung an frozen-Felder ist ein Pyright-Fehler; setattr ist Absicht.
        setattr(settings, "max_attempts", 1)  # noqa: B010
