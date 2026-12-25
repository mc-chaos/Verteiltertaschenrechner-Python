#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_backend_calc_auth.py
# Testing: pytest tests/unit/test_backend_calc_auth.py
# Frameworks: ruff, pytest
"""Unit-Tests für die Backend→calcops-Authentifizierung.

Geprüft wird der RFC-8693-Token-Tausch des Backends, die Weitergabe des
calcops-Tokens an den Rechen-Client, die Verdrahtung im Worker und das
Durchreichen des geprüften Subjekt-Tokens durch den SOAP-Endpunkt. Alle
HTTP-Aufrufe laufen über ``httpx.MockTransport``; es wird kein Netzwerk
benötigt.
"""

import asyncio
import importlib
import urllib.parse
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar, cast
from uuid import UUID

import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider

from services.backend.app import CalculatorServicer, create_backend_app
from services.backend.calc_client import HttpCalculationClient
from services.backend.config import BackendSettings
from services.backend.worker import CalculationWorker
from services.shared.bearer_auth import TokenIdentity
from services.shared.models import CalculationRecord, Operator, SubmitCalculationCommand
from services.shared.proto import calculator_pb2
from tests.unit.support import FakeServicerContext

_CALCULATION_ID = UUID("550e8400-e29b-41d4-a716-446655440000")
_TOKEN_URL = "http://frontend:8000/auth/token-exchange"
_subject_access = "subjekt-token-geheim"
_calcops_access = "calcops-token"
_ENDPOINTS: dict[Operator, str] = {
    "+": "http://calc-add:8002/compute",
    "-": "http://calc-sub:8002/compute",
    "*": "http://calc-mul:8002/compute",
    "/": "http://calc-div:8002/compute",
}


def _token_exchange_module() -> Any:
    """Importiert das Token-Exchange-Modul erst zur Laufzeit.

    In der RED-Phase existiert ``services.backend.token_exchange`` noch nicht;
    der Importfehler ist dann das erwartete Testergebnis.
    """
    return importlib.import_module("services.backend.token_exchange")


# ---------------------------------------------------------------------------
# TokenExchangeClient
# ---------------------------------------------------------------------------


def test_token_exchange_error_is_runtime_error() -> None:
    """``TokenExchangeError`` ist ein ``RuntimeError``."""
    module = _token_exchange_module()
    assert issubclass(module.TokenExchangeError, RuntimeError)


async def test_exchange_posts_rfc8693_form_with_defaults() -> None:
    """Der Tausch sendet alle RFC-8693-Felder mit den Defaults und liefert das Token."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"access_token": _calcops_access, "token_type": "Bearer"})

    module = _token_exchange_module()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = module.TokenExchangeClient(_TOKEN_URL, client=http)
        token = await client.exchange(_subject_access)

    assert token == _calcops_access
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == _TOKEN_URL
    assert request.headers["content-type"] == "application/x-www-form-urlencoded"
    form = dict(urllib.parse.parse_qsl(request.content.decode("utf-8")))
    assert form == {
        "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
        "subject_token": _subject_access,
        "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
        "audience": "calcops",
        "scope": "invoke",
    }


async def test_exchange_forwards_custom_audience_and_scope() -> None:
    """Abweichende ``audience`` und ``scope`` überschreiben die Defaults im Formular."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"access_token": _calcops_access})

    module = _token_exchange_module()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = module.TokenExchangeClient(_TOKEN_URL, client=http)
        await client.exchange(_subject_access, audience="calcops-intern", scope="invoke read")

    form = dict(urllib.parse.parse_qsl(requests[0].content.decode("utf-8")))
    assert form["audience"] == "calcops-intern"
    assert form["scope"] == "invoke read"
    assert form["subject_token"] == _subject_access


@pytest.mark.parametrize("status_code", [400, 401, 500])
async def test_exchange_rejects_non_200_without_leaking_tokens(status_code: int) -> None:
    """Jede Nicht-200-Antwort wird zum ``TokenExchangeError`` ohne Token im Text."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code,
            json={"error": "invalid_grant", "access_token": "streng-geheimes-calcops-token"},
        )

    module = _token_exchange_module()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = module.TokenExchangeClient(_TOKEN_URL, client=http)
        with pytest.raises(module.TokenExchangeError) as excinfo:
            await client.exchange(_subject_access)

    message = str(excinfo.value)
    assert _subject_access not in message
    assert "streng-geheimes-calcops-token" not in message


async def test_exchange_maps_transport_error_without_leaking_token() -> None:
    """Ein Transportfehler wird zum ``TokenExchangeError`` ohne Token im Text."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Verbindung fehlgeschlagen", request=request)

    module = _token_exchange_module()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = module.TokenExchangeClient(_TOKEN_URL, client=http)
        with pytest.raises(module.TokenExchangeError) as excinfo:
            await client.exchange(_subject_access)

    assert _subject_access not in str(excinfo.value)


@pytest.mark.parametrize(
    "issuer",
    ["http://frontend:8000", "https://auth.example.test"],
)
async def test_from_settings_posts_exchange_to_issuer_token_exchange(issuer: str) -> None:
    """``from_settings`` leitet die Exchange-URL exakt aus ``auth_issuer`` ab."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"access_token": _calcops_access})

    module = _token_exchange_module()
    settings = BackendSettings(auth_issuer=issuer)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = module.TokenExchangeClient.from_settings(settings, client=http)
        token = await client.exchange(_subject_access)

    assert token == _calcops_access
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert str(requests[0].url) == f"{issuer}/auth/token-exchange"


class _RecordingAsyncClient:
    """Ersatz für ``httpx.AsyncClient``, der nur die POST-URLs festhält."""

    posted_urls: ClassVar[list[str]] = []

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Ignoriert Argumente; der Ersatz braucht keine Verbindung."""
        del args, kwargs

    async def __aenter__(self) -> "_RecordingAsyncClient":
        """Gibt sich selbst als Kontextmanager-Wert zurück."""
        return self

    async def __aexit__(self, *args: object) -> None:
        """Schließt den Ersatz ohne Aktion."""
        del args

    async def post(self, url: str, **kwargs: Any) -> httpx.Response:
        """Protokolliert die URL und antwortet mit einem gültigen Access-Token."""
        del kwargs
        type(self).posted_urls.append(url)
        return httpx.Response(200, json={"access_token": _calcops_access})


async def test_from_settings_without_client_uses_own_http_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne übergebenen Client sendet ``exchange`` über einen selbst erzeugten HTTP-Client."""
    _RecordingAsyncClient.posted_urls.clear()
    monkeypatch.setattr(httpx, "AsyncClient", _RecordingAsyncClient)
    module = _token_exchange_module()

    client = module.TokenExchangeClient.from_settings(BackendSettings())
    token = await client.exchange(_subject_access)

    assert token == _calcops_access
    assert _RecordingAsyncClient.posted_urls == [_TOKEN_URL]


# ---------------------------------------------------------------------------
# HttpCalculationClient mit Bearer-Token
# ---------------------------------------------------------------------------


async def test_compute_sends_bearer_authorization_header() -> None:
    """Mit ``bearer_token`` trägt jede Anfrage den Authorization-Header."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"result": "3"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS)
        compute = cast(Any, client.compute)
        result = await compute("+", "1", "2", bearer_token=_calcops_access)

    assert result == "3"
    assert requests[0].headers["authorization"] == f"Bearer {_calcops_access}"


async def test_compute_without_bearer_token_omits_authorization_header() -> None:
    """Ohne ``bearer_token`` bleibt der bisherige Aufruf ohne Authorization-Header."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"result": "3"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS)
        await client.compute("+", "1", "2")

    assert "authorization" not in requests[0].headers


async def test_compute_sends_bearer_header_on_every_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Auch wiederholte Versuche nach Transportfehlern tragen den Bearer-Header."""
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) < 3:
            raise httpx.ConnectError("Verbindung fehlgeschlagen", request=request)
        return httpx.Response(200, json={"result": "3"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpCalculationClient(http, _ENDPOINTS, max_attempts=3)
        compute = cast(Any, client.compute)
        result = await compute("+", "1", "2", bearer_token=_calcops_access)

    assert result == "3"
    assert len(requests) == 3
    assert all(
        request.headers["authorization"] == f"Bearer {_calcops_access}" for request in requests
    )
    assert len(sleeps) == 2


# ---------------------------------------------------------------------------
# CalculationWorker: Token-Tausch vor dem calcops-Aufruf
# ---------------------------------------------------------------------------


class _FakeRepository:
    """In-Memory-Ersatz für die Persistenz mit Aufrufprotokoll."""

    def __init__(self) -> None:
        """Initialisiert das leere Aufrufprotokoll."""
        self.calls: list[tuple[SubmitCalculationCommand, Decimal]] = []

    async def insert_calculation(
        self,
        cmd: SubmitCalculationCommand,
        result: Decimal,
    ) -> datetime:
        """Protokolliert den Schreibvorgang und liefert einen festen Zeitstempel."""
        self.calls.append((cmd, result))
        return datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC)


class _FakePublisher:
    """In-Memory-Ersatz für den MQ-Publisher mit Aufrufprotokoll."""

    def __init__(self) -> None:
        """Initialisiert leere Erfolgs- und Fehlerprotokolle."""
        self.success: list[CalculationRecord] = []
        self.errors: list[tuple[UUID, str]] = []

    async def publish_success(self, record: CalculationRecord, traceparent: str) -> None:
        """Protokolliert eine Erfolgsmeldung."""
        del traceparent
        self.success.append(record)

    async def publish_error(
        self,
        calculation_id: UUID,
        detail: str,
        traceparent: str,
    ) -> None:
        """Protokolliert eine Fehlermeldung."""
        del traceparent
        self.errors.append((calculation_id, detail))


class _RecordingCalcClient:
    """Rechen-Client-Ersatz, der das übergebene Bearer-Token festhält."""

    def __init__(self, *, result: str = "3") -> None:
        """Initialisiert das Aufrufprotokoll und das Ergebnis."""
        self.calls: list[tuple[Operator, str, str, str | None]] = []
        self.result = result

    async def compute(
        self,
        operator: Operator,
        operand_a: str,
        operand_b: str,
        bearer_token: str | None = None,
    ) -> str:
        """Protokolliert den Aufruf samt Bearer-Token und liefert das Ergebnis."""
        self.calls.append((operator, operand_a, operand_b, bearer_token))
        return self.result


class _RecordingExchanger:
    """Token-Exchanger-Ersatz, der Subjekt-Token und Fehler konfigurierbar macht."""

    def __init__(self, *, token: str = _calcops_access, error: Exception | None = None) -> None:
        """Initialisiert das Protokoll, das Rückgabe-Token und einen optionalen Fehler."""
        self.subject_tokens: list[str] = []
        self.token = token
        self.error = error

    async def exchange(
        self,
        subject_token: str,
        audience: str = "calcops",
        scope: str = "invoke",
    ) -> str:
        """Protokolliert den Tausch und liefert das Token oder löst den Fehler aus."""
        del audience, scope
        self.subject_tokens.append(subject_token)
        if self.error is not None:
            raise self.error
        return self.token


def _command() -> SubmitCalculationCommand:
    """Baut einen gültigen Berechnungsauftrag."""
    return SubmitCalculationCommand(
        calculation_id=_CALCULATION_ID,
        operand_a="1",
        operator="+",
        operand_b="2",
    )


def _make_worker(
    calc_client: _RecordingCalcClient,
    token_exchanger: _RecordingExchanger | None = None,
) -> tuple[Any, _FakePublisher]:
    """Erzeugt einen Worker mit Fakes und ohne echte DB, MQ oder calcops."""
    publisher = _FakePublisher()
    tasks: set[asyncio.Task[None]] = set()
    factory = cast(Any, CalculationWorker)
    worker = factory(
        _FakeRepository(),
        publisher,
        TracerProvider().get_tracer("backend-calc-auth-test"),
        tasks,
        calc_client=calc_client,
        token_exchanger=token_exchanger,
    )
    return worker, publisher


async def test_worker_exchanges_subject_token_and_forwards_calcops_token() -> None:
    """Der Worker tauscht das Subjekt-Token und reicht das calcops-Token an ``compute``."""
    calc_client = _RecordingCalcClient()
    exchanger = _RecordingExchanger()
    worker, publisher = _make_worker(calc_client, exchanger)

    worker.schedule(_command(), subject_token=_subject_access)
    await worker.drain()

    assert exchanger.subject_tokens == [_subject_access]
    assert calc_client.calls == [("+", "1", "2", _calcops_access)]
    assert len(publisher.success) == 1
    assert publisher.errors == []


async def test_worker_without_subject_token_keeps_plain_compute() -> None:
    """Ohne Subjekt-Token wird nicht getauscht und ``compute`` ohne Bearer-Token gerufen."""
    calc_client = _RecordingCalcClient()
    exchanger = _RecordingExchanger()
    worker, _publisher = _make_worker(calc_client, exchanger)

    worker.schedule(_command())
    await worker.drain()

    assert exchanger.subject_tokens == []
    assert calc_client.calls == [("+", "1", "2", None)]


async def test_worker_exchange_failure_publishes_error_without_calcops_call() -> None:
    """Ein fehlgeschlagener Tausch wird wie ein Berechnungsfehler behandelt."""
    module = _token_exchange_module()
    calc_client = _RecordingCalcClient()
    exchanger = _RecordingExchanger(error=module.TokenExchangeError("Token-Tausch fehlgeschlagen"))
    worker, publisher = _make_worker(calc_client, exchanger)

    worker.schedule(_command(), subject_token=_subject_access)
    await worker.drain()

    assert calc_client.calls == []
    assert publisher.success == []
    assert len(publisher.errors) == 1
    calculation_id, _detail = publisher.errors[0]
    assert calculation_id == _CALCULATION_ID


# ---------------------------------------------------------------------------
# gRPC-Endpunkt: Weitergabe des geprüften Subjekt-Tokens
# ---------------------------------------------------------------------------


class _StaticValidator:
    """Validator-Ersatz, der eine feste Identität liefert und den Header prüft."""

    def __init__(self, expected_authorization: str) -> None:
        """Speichert den erwarteten Authorization-Header."""
        self.expected_authorization = expected_authorization

    async def validate(
        self,
        authorization: str | None,
        *,
        audience: str,
        required_scope: str | None = None,
    ) -> TokenIdentity:
        """Prüft Header und Zielgruppe und liefert eine feste Identität."""
        del required_scope
        assert authorization == self.expected_authorization
        assert audience == "backend"
        return TokenIdentity(
            subject="7",
            name="ada",
            role="user",
            scopes=frozenset(),
        )


class _RecordingWorker:
    """Worker-Ersatz, der die Schedule-Argumente festhält."""

    def __init__(self) -> None:
        """Initialisiert das leere Schedule-Protokoll."""
        self.scheduled: list[tuple[SubmitCalculationCommand, str | None]] = []

    def schedule(
        self,
        cmd: SubmitCalculationCommand,
        subject_token: str | None = None,
    ) -> None:
        """Protokolliert Auftrag und Subjekt-Token."""
        self.scheduled.append((cmd, subject_token))


async def test_grpc_endpoint_forwards_subject_token_to_schedule() -> None:
    """``SubmitCalculation`` reicht das geprüfte Bearer-Token als Subjekt-Token weiter."""
    worker = _RecordingWorker()
    validator = _StaticValidator(f"Bearer {_subject_access}")
    app = create_backend_app(
        settings=BackendSettings(),
        repository=_FakeRepository(),
        publisher=_FakePublisher(),
        token_validator=cast(Any, validator),
        tracer_provider=TracerProvider(),
    )
    app.state.worker = worker
    counter = app.state.meter_provider.get_meter("test").create_counter("test")
    servicer = CalculatorServicer(app, cast(Any, validator), app.state.logger, counter)
    context = FakeServicerContext((("authorization", f"Bearer {_subject_access}"),))

    response = await servicer.SubmitCalculation(  # type: ignore[arg-type]
        calculator_pb2.SubmitCalculationRequest(
            calculation_id=str(_CALCULATION_ID),
            operand_a="1",
            operator="+",
            operand_b="2",
        ),
        context,
    )

    assert context.status_code is None
    assert response.status == "accepted"
    assert len(worker.scheduled) == 1
    _scheduled_command, subject_token = worker.scheduled[0]
    assert subject_token == _subject_access


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
