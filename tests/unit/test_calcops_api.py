#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_calcops_api.py
# Testing: pytest tests/unit/test_calcops_api.py
# Frameworks: ruff, pytest
"""Unit-Tests für die calcops-Microservices: HTTP-Vertrag, Konfiguration und OTel.

Die Tests erzeugen die App über ``create_calcops_app`` mit injizierten
SDK-Providern und prüfen sie über ``httpx``-ASGI-Transport. Es werden weder
Netzwerk, Datenbank noch Collector benötigt. Alle Fehlertexte werden wörtlich
gegen die Spezifikation ``2026-12-09-calcops-design.md`` geprüft. Die
Bearer-Prüfung folgt ``2026-12-15-auth-multiuser-design.md`` (Abschnitt 4.3,
5.2, 5.3, 7): echte Tokens aus :class:`TokenIssuer`, Validatoren mit
:class:`StaticKeyResolver`.
"""

import dataclasses
from decimal import Decimal
from functools import cache
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

import services.calcops.app as calcops_app_module
from services.calcops.app import create_calcops_app
from services.calcops.config import CalcopsSettings
from services.frontend.auth import tokens as tokens_module
from services.frontend.auth.tokens import TokenIssuer
from services.shared.bearer_auth import BearerTokenValidator, StaticKeyResolver
from services.shared.decimal_math import parse_operand

_INVALID_OPERAND_DETAIL = (
    "operand_a und operand_b müssen endliche Dezimalzahlen mit höchstens 10 "
    "Nachkommastellen im Bereich [-1e12, 1e12] sein."
)
_FIELDS_DETAIL = "Der Request-Body darf genau operand_a und operand_b enthalten."
_DIVISION_BY_ZERO_DETAIL = "Division durch Null ist nicht erlaubt."
_BAD_JSON_DETAIL = "Der Request-Body ist kein gültiges JSON."
_PAYLOAD_TOO_LARGE_DETAIL = "Der Request-Body überschreitet das Limit von 64 KiB."
_OPERATOR_ENV_ERROR = "CALC_OPERATOR muss genau einer der Werte +, -, * oder / sein."

_ISSUER = "http://frontend:8000"
_OTHER_ISSUER = "http://frontend-other:8000"
_CALCOPS_AUDIENCE = "calcops"
_BEARER_CHALLENGE = 'Bearer realm="verteilter-taschenrechner", error="invalid_token"'

_SERVICE_NAMES = {"+": "calc-add", "-": "calc-sub", "*": "calc-mul", "/": "calc-div"}


def _settings_from_env(monkeypatch: pytest.MonkeyPatch, operator: str) -> CalcopsSettings:
    """Erzeugt Einstellungen mit Default-Werten und festem Operator aus der Umgebung."""
    monkeypatch.setenv("CALC_OPERATOR", operator)
    monkeypatch.delenv("CALC_PORT", raising=False)
    monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    return CalcopsSettings.from_env()


@cache
def _auth() -> tuple[TokenIssuer, BearerTokenValidator]:
    """Erzeugt einmalig einen Test-Aussteller und den passenden Validator."""
    issuer = TokenIssuer(issuer=_ISSUER, ttl_seconds=60)
    return issuer, _validator_for(issuer)


def _validator_for(issuer: TokenIssuer, *, expected_issuer: str = _ISSUER) -> BearerTokenValidator:
    """Baut einen Validator, der nur den Schlüssel dieses Ausstellers kennt."""
    keys = cast(list[dict[str, Any]], issuer.jwks()["keys"])
    public_key = RSAAlgorithm.from_jwk(keys[0])
    resolver = StaticKeyResolver({issuer.kid: public_key})
    return BearerTokenValidator(resolver, issuer=expected_issuer)


def _token(
    *,
    issuer: TokenIssuer | None = None,
    subject: str = "7",
    name: str = "ada",
    role: str = "user",
    audience: str = _CALCOPS_AUDIENCE,
    scope: str | None = "invoke",
) -> str:
    """Stellt ein gültiges calcops-Test-Token mit konfigurierbaren Claims aus."""
    active_issuer = issuer if issuer is not None else _auth()[0]
    return active_issuer.issue(
        subject=subject,
        name=name,
        role=role,
        audience=audience,
        scope=scope,
    )


def _token_with_type(monkeypatch: pytest.MonkeyPatch, typ: str) -> str:
    """Stellt über den echten Aussteller ein Token mit abweichendem ``typ`` aus.

    Die Token-Typ-Konstante des Ausstellers wird für die Dauer des Tests
    ersetzt, damit ein sonst nicht erzeugbarer Negativfall entsteht.
    """
    monkeypatch.setattr(tokens_module, "_ACCESS_TOKEN_TYPE", typ)
    return _token()


def _make_app(
    monkeypatch: pytest.MonkeyPatch,
    operator: str,
    *,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    token_validator: BearerTokenValidator | None = None,
) -> FastAPI:
    """Baut eine calcops-App mit isoliertem TracerProvider für den Operator."""
    _, validator = _auth()
    return create_calcops_app(
        settings=_settings_from_env(monkeypatch, operator),
        token_validator=token_validator if token_validator is not None else validator,
        tracer_provider=tracer_provider if tracer_provider is not None else TracerProvider(),
        meter_provider=meter_provider,
    )


def _client(
    app: FastAPI, *, authenticated: bool = True, token: str | None = None
) -> httpx.AsyncClient:
    """Erzeugt einen ASGI-Client, der standardmäßig ein gültiges Token sendet."""
    headers = {"Authorization": f"Bearer {token if token is not None else _token()}"}
    if not authenticated:
        headers = {}
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver", headers=headers)


def _assert_unauthorized(response: httpx.Response, *, token: str | None = None) -> None:
    """Prüft 401, Challenge-Header und die einheitliche Hülle ohne interne Details."""
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == _BEARER_CHALLENGE
    payload = response.json()
    assert set(payload) == {"error"}
    error = payload["error"]
    assert set(error) == {"code", "detail"}
    assert error["code"] == "UNAUTHORIZED"
    detail = error["detail"]
    assert isinstance(detail, str)
    assert detail.strip()
    assert "Traceback" not in detail
    assert "InvalidTokenError" not in detail
    if token is not None:
        assert token not in detail
        assert token not in response.text


def _assert_forbidden(response: httpx.Response) -> None:
    """Prüft 403 und die einheitliche JSON-Fehlerhülle."""
    assert response.status_code == 403
    payload = response.json()
    assert set(payload) == {"error"}
    error = payload["error"]
    assert set(error) == {"code", "detail"}
    assert error["code"] == "FORBIDDEN"
    detail = error["detail"]
    assert isinstance(detail, str)
    assert detail.strip()


def _assert_error(response: httpx.Response, status: int, code: str, detail: str) -> None:
    """Prüft Status und die exakte Fehlerhülle ohne zusätzliche interne Felder."""
    assert response.status_code == status
    assert response.json() == {"error": {"code": code, "detail": detail}}


def _metrics(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """Sammelt alle Metrik-Objekte eines Namens aus einem In-Memory-Reader."""
    found: list[Any] = []
    data = reader.get_metrics_data()
    if data is None:
        return found
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                if metric.name == name:
                    found.append(metric)
    return found


def _metric_points(reader: InMemoryMetricReader, name: str) -> list[Any]:
    """Sammelt alle Datenpunkte einer Metrik aus einem In-Memory-Reader."""
    points: list[Any] = []
    for metric in _metrics(reader, name):
        points.extend(metric.data.data_points)
    return points


# ---------------------------------------------------------------------------
# POST /compute: Erfolg und Formatierung
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("operator", "operand_a", "operand_b", "expected"),
    [
        ("+", "12.5", "4", "16.5"),
        ("-", "12.5", "4", "8.5"),
        ("*", "12.5", "4", "50"),
        ("/", "12.5", "4", "3.125"),
    ],
)
async def test_compute_success_per_operator(
    monkeypatch: pytest.MonkeyPatch,
    operator: str,
    operand_a: str,
    operand_b: str,
    expected: str,
) -> None:
    """Jeder Operator liefert 200 mit exakt formatiertem Ergebnis-String."""
    app = _make_app(monkeypatch, operator)
    async with _client(app) as client:
        response = await client.post(
            "/compute", json={"operand_a": operand_a, "operand_b": operand_b}
        )

    assert response.status_code == 200
    assert response.json() == {"result": expected}


async def test_compute_formats_point_one_plus_point_two_exactly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``0.1 + 0.2`` ergibt exakt ``"0.3"`` ohne Gleitkomma-Artefakte."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "0.1", "operand_b": "0.2"})

    assert response.status_code == 200
    assert response.json() == {"result": "0.3"}


async def test_compute_strips_trailing_fraction_zeros(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein Ergebnis mit Nachkomma-Nullen wird ohne diese ausgegeben."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "1.50", "operand_b": "1.50"})

    assert response.status_code == 200
    assert response.json() == {"result": "3"}


async def test_compute_small_result_without_exponent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sehr kleine Ergebnisse erscheinen in Festkommaschreibweise ohne Exponent."""
    app = _make_app(monkeypatch, "*")
    async with _client(app) as client:
        response = await client.post(
            "/compute", json={"operand_a": "0.0000000001", "operand_b": "1"}
        )

    assert response.status_code == 200
    assert response.json() == {"result": "0.0000000001"}


async def test_compute_accepts_boundary_magnitude(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exakt 1e12 bleibt als Randwert zulässig."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post(
            "/compute", json={"operand_a": "1000000000000", "operand_b": "0"}
        )

    assert response.status_code == 200
    assert response.json() == {"result": "1000000000000"}


# ---------------------------------------------------------------------------
# POST /compute: Eingabevalidierung
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        12.5,
        5,
        True,
        "0.12345678901",
        "1000000000000.1",
        "-1000000000000.1",
        "abc",
        "",
    ],
)
async def test_compute_rejects_invalid_operand_a(
    monkeypatch: pytest.MonkeyPatch, value: object
) -> None:
    """Ungültige Operanden liefern 422 mit Code und exaktem deutschen Text."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": value, "operand_b": "1"})

    _assert_error(response, 422, "INVALID_INPUT", _INVALID_OPERAND_DETAIL)


async def test_compute_rejects_invalid_operand_b(monkeypatch: pytest.MonkeyPatch) -> None:
    """Auch der zweite Operand wird validiert."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "1", "operand_b": "NaN"})

    _assert_error(response, 422, "INVALID_INPUT", _INVALID_OPERAND_DETAIL)


@pytest.mark.parametrize(
    "body",
    [{}, {"operand_a": "1"}, {"operand_b": "1"}],
)
async def test_compute_rejects_missing_fields(
    monkeypatch: pytest.MonkeyPatch, body: dict[str, str]
) -> None:
    """Fehlende Felder liefern 422 mit dem exakten Feld-Text."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post("/compute", json=body)

    _assert_error(response, 422, "INVALID_INPUT", _FIELDS_DETAIL)


@pytest.mark.parametrize("extra_field", ["operator", "foo"])
async def test_compute_rejects_unknown_fields(
    monkeypatch: pytest.MonkeyPatch, extra_field: str
) -> None:
    """Unbekannte Zusatzfelder liefern 422 mit dem exakten Feld-Text."""
    app = _make_app(monkeypatch, "+")
    body = {"operand_a": "1", "operand_b": "2", extra_field: "x"}
    async with _client(app) as client:
        response = await client.post("/compute", json=body)

    _assert_error(response, 422, "INVALID_INPUT", _FIELDS_DETAIL)


@pytest.mark.parametrize("zero", ["0", "0.00", "-0"])
async def test_division_by_zero_rejected_by_div_service(
    monkeypatch: pytest.MonkeyPatch, zero: str
) -> None:
    """Nur der Divisions-Service lehnt ``operand_b == 0`` mit 422 ab."""
    app = _make_app(monkeypatch, "/")
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "1", "operand_b": zero})

    _assert_error(response, 422, "DIVISION_BY_ZERO", _DIVISION_BY_ZERO_DETAIL)


@pytest.mark.parametrize(
    ("operator", "expected"),
    [("+", "5"), ("-", "5"), ("*", "0")],
)
async def test_zero_operand_b_allowed_for_other_operators(
    monkeypatch: pytest.MonkeyPatch, operator: str, expected: str
) -> None:
    """Bei Addition, Subtraktion und Multiplikation ist ``0`` als Operand erlaubt."""
    app = _make_app(monkeypatch, operator)
    async with _client(app) as client:
        response = await client.post("/compute", json={"operand_a": "5", "operand_b": "0"})

    assert response.status_code == 200
    assert response.json() == {"result": expected}


@pytest.mark.parametrize("raw_body", [b'{"operand_a": "1",', b"kein json"])
async def test_malformed_json_returns_400(monkeypatch: pytest.MonkeyPatch, raw_body: bytes) -> None:
    """Nicht wohlgeformtes JSON liefert 400 mit dem exakten deutschen Text."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.post(
            "/compute", content=raw_body, headers={"content-type": "application/json"}
        )

    _assert_error(response, 400, "INVALID_INPUT", _BAD_JSON_DETAIL)


async def test_oversized_json_body_returns_413(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein JSON-Body über 64 KiB wird vor dem Parsen mit 413 abgewiesen."""
    app = _make_app(monkeypatch, "+")
    oversized = b'{"operand_a": "1", "operand_b": "2", "padding": "' + b"x" * (64 * 1024) + b'"}'

    async with _client(app) as client:
        response = await client.post(
            "/compute", content=oversized, headers={"content-type": "application/json"}
        )

    _assert_error(response, 413, "PAYLOAD_TOO_LARGE", _PAYLOAD_TOO_LARGE_DETAIL)


async def test_unknown_path_returns_404(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein unbekannter Pfad liefert 404."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.get("/unbekannt")

    assert response.status_code == 404


async def test_get_compute_returns_405(monkeypatch: pytest.MonkeyPatch) -> None:
    """``GET /compute`` ist nicht erlaubt und liefert 405."""
    app = _make_app(monkeypatch, "+")
    async with _client(app) as client:
        response = await client.get("/compute")

    assert response.status_code == 405


async def test_healthz_returns_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    """``GET /healthz`` liefert ohne Token 200 mit exakt ``{"status": "ok"}``."""
    app = _make_app(monkeypatch, "+")
    async with _client(app, authenticated=False) as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# Konfiguration
# ---------------------------------------------------------------------------


def test_from_env_requires_calc_operator(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne ``CALC_OPERATOR`` bricht ``from_env`` mit der exakten Meldung ab."""
    monkeypatch.delenv("CALC_OPERATOR", raising=False)
    with pytest.raises(ValueError) as excinfo:
        CalcopsSettings.from_env()
    assert str(excinfo.value) == _OPERATOR_ENV_ERROR


@pytest.mark.parametrize("value", ["%", "add", "", "++", " "])
def test_from_env_rejects_invalid_operator(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """Ein ungültiger ``CALC_OPERATOR`` wirft ValueError mit der exakten Meldung."""
    monkeypatch.setenv("CALC_OPERATOR", value)
    with pytest.raises(ValueError) as excinfo:
        CalcopsSettings.from_env()
    assert str(excinfo.value) == _OPERATOR_ENV_ERROR


@pytest.mark.parametrize(
    ("operator", "service_name"),
    [
        ("+", "calculator-add"),
        ("-", "calculator-sub"),
        ("*", "calculator-mul"),
        ("/", "calculator-div"),
    ],
)
def test_from_env_defaults_port_and_service_name(
    monkeypatch: pytest.MonkeyPatch, operator: str, service_name: str
) -> None:
    """Default-Port ist 8002; der Service-Name passt zum Operator."""
    settings = _settings_from_env(monkeypatch, operator)
    assert settings.port == 8002
    assert settings.service_name == service_name


def test_from_env_honors_explicit_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Explizite Werte für Port und Service-Name werden übernommen."""
    monkeypatch.setenv("CALC_OPERATOR", "+")
    monkeypatch.setenv("CALC_PORT", "9100")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "custom-calc")
    settings = CalcopsSettings.from_env()
    assert settings.port == 9100
    assert settings.service_name == "custom-calc"


def test_settings_is_frozen_dataclass(monkeypatch: pytest.MonkeyPatch) -> None:
    """``CalcopsSettings`` ist ein unveränderliches Dataclass."""
    settings = _settings_from_env(monkeypatch, "+")
    assert dataclasses.is_dataclass(settings)
    # Attributzuweisung dispatcht zur __setattr__ der Klasse; der explizite
    # Aufruf belegt das Frozen-Verhalten, ohne statisch ein Read-only-Feld
    # zuzuweisen. Das Objekt ist frisch für diesen Test erzeugt.
    with pytest.raises(dataclasses.FrozenInstanceError):
        CalcopsSettings.__setattr__(settings, "port", 9999)


# ---------------------------------------------------------------------------
# OpenTelemetry
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("operator", ["+", "-", "*", "/"])
async def test_compute_span_has_operator_and_service_attributes(
    monkeypatch: pytest.MonkeyPatch, operator: str
) -> None:
    """Der Span ``calculator.compute`` trägt Operator und Container-Namen."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    app = _make_app(monkeypatch, operator, tracer_provider=provider)
    try:
        async with _client(app) as client:
            response = await client.post("/compute", json={"operand_a": "12.5", "operand_b": "4"})
        compute_spans = [
            span for span in exporter.get_finished_spans() if span.name == "calculator.compute"
        ]
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        provider.shutdown()

    assert response.status_code == 200
    assert len(compute_spans) == 1
    attributes = compute_spans[0].attributes
    assert attributes is not None
    assert attributes["calculation.operator"] == operator
    assert attributes["calculation.service"] == _SERVICE_NAMES[operator]


async def test_compute_records_ok_counter_and_duration_histogram(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Erfolg zählt ``status=ok`` und erzeugt das Dauer-Histogramm in ms."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    app = _make_app(monkeypatch, "+", meter_provider=meter_provider)
    try:
        async with _client(app) as client:
            response = await client.post("/compute", json={"operand_a": "12.5", "operand_b": "4"})
        counter_points = _metric_points(reader, "calculator.calcops.computations")
        histograms = _metrics(reader, "calculator.calcops.compute.duration")
        histogram_points = _metric_points(reader, "calculator.calcops.compute.duration")
    finally:
        meter_provider.shutdown()

    assert response.status_code == 200
    assert any(
        point.attributes == {"operator": "+", "status": "ok"} and point.value == 1
        for point in counter_points
    )
    assert histograms
    assert histograms[0].unit == "ms"
    assert histogram_points


async def test_invalid_input_records_error_counter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein ungültiger Operand zählt als ``status=error``."""
    reader = InMemoryMetricReader()
    meter_provider = MeterProvider(metric_readers=[reader])
    app = _make_app(monkeypatch, "+", meter_provider=meter_provider)
    try:
        async with _client(app) as client:
            response = await client.post("/compute", json={"operand_a": "NaN", "operand_b": "1"})
        counter_points = _metric_points(reader, "calculator.calcops.computations")
    finally:
        meter_provider.shutdown()

    assert response.status_code == 422
    assert any(
        point.attributes == {"operator": "+", "status": "error"} and point.value == 1
        for point in counter_points
    )


async def test_healthz_creates_no_server_span(monkeypatch: pytest.MonkeyPatch) -> None:
    """``/healthz`` erzeugt keinen Server-Span, ``/compute`` schon."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    app = _make_app(monkeypatch, "+", tracer_provider=provider)
    try:
        async with _client(app) as client:
            health_response = await client.get("/healthz")
            compute_response = await client.post(
                "/compute", json={"operand_a": "1", "operand_b": "2"}
            )
        server_span_names = [
            span.name for span in exporter.get_finished_spans() if span.kind == SpanKind.SERVER
        ]
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        provider.shutdown()

    assert health_response.status_code == 200
    assert compute_response.status_code == 200
    assert "POST /compute" in server_span_names
    assert not any("healthz" in name for name in server_span_names)


class _RecordingTracerProvider(TracerProvider):
    """SDK-TracerProvider, der seine ``shutdown``-Aufrufe zählt."""

    def __init__(self) -> None:
        """Initialisiert den Provider mit leerem Zähler."""
        super().__init__()
        self.shutdown_calls = 0

    def shutdown(self) -> None:
        """Zählt den Aufruf und fährt den SDK-Provider herunter."""
        self.shutdown_calls += 1
        super().shutdown()


async def test_lifespan_shuts_down_self_created_tracer_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Der Lifespan fährt den selbst erzeugten TracerProvider herunter."""
    provider = _RecordingTracerProvider()

    def fake_configure_otel(**kwargs: object) -> _RecordingTracerProvider:
        """Liefert den aufzeichnenden Provider statt der echten OTel-Konfiguration."""
        del kwargs
        return provider

    monkeypatch.setattr(calcops_app_module, "configure_otel", fake_configure_otel)
    _, validator = _auth()
    app = create_calcops_app(
        settings=_settings_from_env(monkeypatch, "+"),
        token_validator=validator,
    )
    try:
        async with app.router.lifespan_context(app):
            pass
        shutdown_calls = provider.shutdown_calls
    finally:
        FastAPIInstrumentor.uninstrument_app(app)

    assert shutdown_calls == 1


async def test_lifespan_keeps_injected_tracer_provider_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ein injizierter TracerProvider wird vom Lifespan nicht heruntergefahren."""
    provider = _RecordingTracerProvider()
    app = _make_app(monkeypatch, "+", tracer_provider=provider)
    try:
        async with app.router.lifespan_context(app):
            pass
        shutdown_calls = provider.shutdown_calls
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        provider.shutdown()

    assert shutdown_calls == 0


@pytest.mark.parametrize("preload_ok", [True, False])
async def test_lifespan_preloads_jwks_best_effort(
    monkeypatch: pytest.MonkeyPatch, preload_ok: bool
) -> None:
    """Der Lifespan lädt die JWKS vor; ein Fehler verhindert den Start nicht."""
    preloads: list[bool] = []

    class _RecordingResolver:
        """JWKS-Resolver-Ersatz, der den Preload protokolliert."""

        def __init__(self, jwks_url: str) -> None:
            """Speichert die konfigurierte JWKS-URL."""
            self.jwks_url = jwks_url

        async def preload(self) -> bool:
            """Protokolliert den Preload und meldet das konfigurierte Ergebnis."""
            preloads.append(preload_ok)
            return preload_ok

        async def resolve(self, kid: str | None) -> object | None:
            """Meldet jeden Schlüssel als unbekannt."""
            del kid
            return None

    monkeypatch.setattr(calcops_app_module, "JwksKeyResolver", _RecordingResolver)
    provider = TracerProvider()
    app = create_calcops_app(
        settings=_settings_from_env(monkeypatch, "+"),
        tracer_provider=provider,
    )
    try:
        async with app.router.lifespan_context(app):
            pass
    finally:
        FastAPIInstrumentor.uninstrument_app(app)
        provider.shutdown()

    assert preloads == [preload_ok]


# ---------------------------------------------------------------------------
# parse_operand
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12.5", Decimal("12.5")),
        ("-3", Decimal("-3")),
        ("0", Decimal("0")),
        ("0.0000000001", Decimal("0.0000000001")),
        ("1.1234567890", Decimal("1.1234567890")),
        ("1000000000000", Decimal("1000000000000")),
        ("-1000000000000", Decimal("-1000000000000")),
    ],
)
def test_parse_operand_valid_values(value: str, expected: Decimal) -> None:
    """Gültige Festkomma-Strings werden als Decimal zurückgegeben."""
    assert parse_operand(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "sNaN",
        "0.12345678901",
        "1000000000000.1",
        "-1000000000001",
        "abc",
        "",
        5,
        12.5,
        True,
        None,
        Decimal("1"),
        ["1"],
    ],
)
def test_parse_operand_rejects_invalid_values(value: object) -> None:
    """Nicht-Strings, nicht-endliche und zu große oder zu präzise Werte werfen ValueError."""
    with pytest.raises(ValueError):
        parse_operand(value)


# ---------------------------------------------------------------------------
# Bearer-Authentifizierung von POST /compute
# ---------------------------------------------------------------------------

_COMPUTE_BODY = {"operand_a": "1", "operand_b": "2"}


async def test_compute_without_token_returns_401_with_challenge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Authorization-Header antwortet ``/compute`` mit 401 und Challenge."""
    app = _make_app(monkeypatch, "+")
    async with _client(app, authenticated=False) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_unauthorized(response)


async def test_compute_with_malformed_token_returns_401(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein nicht als JWT lesbarer Bearer-Wert wird abgewiesen."""
    app = _make_app(monkeypatch, "+")
    token = "kein-jwt"
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_unauthorized(response, token=token)


async def test_compute_with_expired_token_returns_401(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein abgelaufenes Token wird abgewiesen."""
    expired_issuer = TokenIssuer(issuer=_ISSUER, ttl_seconds=-60)
    app = _make_app(monkeypatch, "+", token_validator=_validator_for(expired_issuer))
    token = _token(issuer=expired_issuer)
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_unauthorized(response, token=token)


async def test_compute_with_wrong_audience_returns_401(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein Token für einen anderen Empfänger ist für calcops ungültig."""
    app = _make_app(monkeypatch, "+")
    token = _token(audience="backend")
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_unauthorized(response, token=token)


async def test_compute_with_wrong_issuer_returns_401(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ein korrekt signiertes Token eines fremden Ausstellers wird abgewiesen."""
    foreign_issuer = TokenIssuer(issuer=_OTHER_ISSUER, ttl_seconds=60)
    app = _make_app(
        monkeypatch,
        "+",
        token_validator=_validator_for(foreign_issuer, expected_issuer=_ISSUER),
    )
    token = _token(issuer=foreign_issuer)
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_unauthorized(response, token=token)


@pytest.mark.parametrize("typ", ["JWT", "access+jwt"])
async def test_compute_rejects_token_with_wrong_type(
    monkeypatch: pytest.MonkeyPatch, typ: str
) -> None:
    """Nur ``typ=at+jwt`` wird akzeptiert."""
    token = _token_with_type(monkeypatch, typ)
    app = _make_app(monkeypatch, "+")
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_unauthorized(response, token=token)


@pytest.mark.parametrize("scope", [None, "", "read"])
async def test_compute_without_invoke_scope_returns_403(
    monkeypatch: pytest.MonkeyPatch, scope: str | None
) -> None:
    """Gültige Identität ohne Scope ``invoke`` erhält 403 statt 401."""
    app = _make_app(monkeypatch, "+")
    token = _token(scope=scope)
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_forbidden(response)


async def test_compute_without_invoke_scope_returns_403_with_constant_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """403 liefert den festen deutschen Text statt der Exception-Meldung."""
    app = _make_app(monkeypatch, "+")
    token = _token(scope="read")
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    _assert_error(
        response,
        403,
        "FORBIDDEN",
        "Das Bearer-Token hat nicht den erforderlichen Scope.",
    )


async def test_compute_accepts_invoke_scope_among_others(monkeypatch: pytest.MonkeyPatch) -> None:
    """``invoke`` zählt als eigenständiges Wort innerhalb des Scope-Strings."""
    app = _make_app(monkeypatch, "+")
    token = _token(scope="read invoke")
    async with _client(app, token=token) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    assert response.status_code == 200
    assert response.json() == {"result": "3"}


async def test_token_is_checked_before_body_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne Token wird 401 geliefert, nicht die 400 des kaputten Bodys."""
    app = _make_app(monkeypatch, "+")
    async with _client(app, authenticated=False) as client:
        response = await client.post(
            "/compute",
            content=b"kein json",
            headers={"content-type": "application/json"},
        )

    _assert_unauthorized(response)


async def test_missing_token_is_rejected_without_injected_validator(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Injektion ist der Default fail-closed und weist einen Request ab."""
    monkeypatch.setenv("CALC_OPERATOR", "+")
    app = create_calcops_app(
        settings=CalcopsSettings.from_env(),
        tracer_provider=TracerProvider(),
    )
    async with _client(app, authenticated=False) as client:
        response = await client.post("/compute", json=_COMPUTE_BODY)

    assert response.status_code == 401


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))
