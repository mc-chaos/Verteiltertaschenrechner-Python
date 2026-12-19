#!/usr/bin/env python3
# Linting: ruff check services/calcops/app.py
# Testing: pytest tests/unit/test_calcops_api.py
# Frameworks: ruff, pytest
"""FastAPI-Anwendung der Berechnungs-Microservices (calcops)."""

import json
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal, cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.metrics import Counter, Histogram
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import Tracer

from services.calcops.config import CalcopsSettings
from services.shared.bearer_auth import (
    BearerTokenValidator,
    InsufficientScopeError,
    InvalidTokenError,
    JwksKeyResolver,
)
from services.shared.decimal_math import (
    compute_result,
    format_decimal_fixed,
    parse_operand,
)
from services.shared.http_body import (
    BodyLimitExceededError,
    InvalidContentLengthError,
    read_limited_body,
)
from services.shared.otel import (
    configure_otel,
    configure_otel_logs,
    configure_otel_metrics,
    ensure_otel_log_handler,
)
from services.shared.service_names import container_name
from services.shared.version import API_VERSION

_EXCLUDE_SPANS: list[Literal["receive", "send"]] = ["receive", "send"]
_LOGGER_NAME = "calculator.calcops"
_METER_NAME = "calculator.calcops"
_EXPECTED_FIELDS = frozenset({"operand_a", "operand_b"})
_CALCOPS_AUDIENCE = "calcops"
_INVOKE_SCOPE = "invoke"
_BEARER_CHALLENGE = 'Bearer realm="verteilter-taschenrechner", error="invalid_token"'
_UNAUTHORIZED_STATUS = 401
_FORBIDDEN_STATUS = 403
_UNAUTHORIZED_DETAIL = "Das Bearer-Token fehlt oder ist ungültig."
_FORBIDDEN_DETAIL = "Das Bearer-Token hat nicht den erforderlichen Scope."

_INVALID_OPERAND_DETAIL = (
    "operand_a und operand_b müssen endliche Dezimalzahlen mit höchstens 10 "
    "Nachkommastellen im Bereich [-1e12, 1e12] sein."
)
_FIELDS_DETAIL = "Der Request-Body darf genau operand_a und operand_b enthalten."
_DIVISION_BY_ZERO_DETAIL = "Division durch Null ist nicht erlaubt."
_BAD_JSON_DETAIL = "Der Request-Body ist kein gültiges JSON."
_INVALID_CONTENT_LENGTH_DETAIL = "Der Content-Length-Header ist ungültig."
_PAYLOAD_TOO_LARGE_DETAIL = "Der Request-Body überschreitet das Limit von 64 KiB."
_MAX_COMPUTE_BODY_BYTES = 64 * 1024


def create_calcops_app(
    settings: CalcopsSettings | None = None,
    tracer_provider: TracerProvider | None = None,
    meter_provider: MeterProvider | None = None,
    logger_provider: LoggerProvider | None = None,
    token_validator: BearerTokenValidator | None = None,
) -> FastAPI:
    """Erzeugt die konfigurierte calcops-Anwendung.

    Tests können eigene SDK-Provider injizieren, ohne Netzwerkverbindungen zu
    öffnen. Ohne injizierte Provider werden die Provider aus der Umgebung
    konfiguriert.

    Args:
        settings: Optionale Laufzeitkonfiguration; sonst aus der Umgebung.
        tracer_provider: Optionaler TracerProvider; sonst aus der Umgebung.
        meter_provider: Optionaler MeterProvider; sonst aus der Umgebung.
        logger_provider: Optionaler LoggerProvider; sonst aus der Umgebung.
        token_validator: Optionaler Bearer-Token-Validator. Ohne Angabe wird
            ein fail-closed-Validator gegen die konfigurierte JWKS gebaut.

    Returns:
        Konfigurierte FastAPI-Anwendung mit Compute- und Health-Endpunkt.
    """
    resolved_settings = settings or CalcopsSettings.from_env()
    jwks_resolver: JwksKeyResolver | None = None
    if token_validator is not None:
        resolved_token_validator = token_validator
    else:
        jwks_resolver = JwksKeyResolver(resolved_settings.auth_jwks_url)
        resolved_token_validator = BearerTokenValidator(
            jwks_resolver,
            issuer=resolved_settings.auth_issuer,
        )
    owns_tracer_provider = tracer_provider is None
    provider = tracer_provider or configure_otel(
        service_name=resolved_settings.service_name,
        otlp_grpc_endpoint=resolved_settings.otlp_grpc_endpoint,
    )
    owns_meter_provider = meter_provider is None
    resolved_meter_provider = meter_provider or configure_otel_metrics(
        service_name=resolved_settings.service_name,
        otlp_grpc_endpoint=resolved_settings.otlp_grpc_endpoint,
    )
    owns_logger_provider = logger_provider is None
    resolved_logger_provider = logger_provider or configure_otel_logs(
        service_name=resolved_settings.service_name,
        otlp_grpc_endpoint=resolved_settings.otlp_grpc_endpoint,
    )
    logger = ensure_otel_log_handler(_LOGGER_NAME, resolved_logger_provider)
    meter = resolved_meter_provider.get_meter(_METER_NAME)
    computations_counter: Counter = meter.create_counter(
        "calculator.calcops.computations",
        unit="1",
    )
    duration_histogram: Histogram = meter.create_histogram(
        "calculator.calcops.compute.duration",
        unit="ms",
    )
    tracer: Tracer = provider.get_tracer(__name__)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
        """Lädt die JWKS vor und fährt selbst erzeugte SDK-Provider sauber herunter."""
        if jwks_resolver is not None and not await jwks_resolver.preload():
            logger.warning(
                "JWKS konnte beim Start nicht geladen werden; Tokens bleiben fail-closed."
            )
        yield
        if owns_tracer_provider:
            provider.shutdown()
        if owns_logger_provider:
            resolved_logger_provider.shutdown()
        if owns_meter_provider:
            resolved_meter_provider.shutdown()

    app = FastAPI(
        title="Verteilter Taschenrechner Berechnungs-Microservice",
        version=API_VERSION,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.tracer = tracer
    app.state.logger = logger

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=provider,
        meter_provider=resolved_meter_provider,
        excluded_urls="/healthz",
        exclude_spans=_EXCLUDE_SPANS,
    )

    def _error_response(
        status_code: int,
        code: str,
        detail: str,
        headers: dict[str, str] | None = None,
    ) -> JSONResponse:
        """Erzeugt die einheitliche JSON-Fehlerhülle."""
        return JSONResponse(
            status_code=status_code,
            content={"error": {"code": code, "detail": detail}},
            headers=headers,
        )

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        """Liefert den leichtgewichtigen Liveness-Status."""
        return {"status": "ok"}

    @app.post("/compute")
    async def compute(request: Request) -> JSONResponse:
        """Prüft Bearer-Token, validiert die Operanden und liefert das Ergebnis."""
        operator = resolved_settings.operator
        service_name = container_name(operator)

        try:
            await resolved_token_validator.validate(
                request.headers.get("authorization"),
                audience=_CALCOPS_AUDIENCE,
                required_scope=_INVOKE_SCOPE,
            )
        except InvalidTokenError as exc:
            logger.warning("Compute-Request ohne gültiges Bearer-Token abgewiesen: %s", exc)
            return _error_response(
                _UNAUTHORIZED_STATUS,
                "UNAUTHORIZED",
                _UNAUTHORIZED_DETAIL,
                headers={"WWW-Authenticate": _BEARER_CHALLENGE},
            )
        except InsufficientScopeError as exc:
            logger.warning("Compute-Request mit unzureichendem Scope abgewiesen: %s", exc)
            return _error_response(_FORBIDDEN_STATUS, "FORBIDDEN", _FORBIDDEN_DETAIL)

        try:
            raw_body = await read_limited_body(request, _MAX_COMPUTE_BODY_BYTES)
        except InvalidContentLengthError:
            computations_counter.add(1, {"operator": operator, "status": "error"})
            return _error_response(400, "INVALID_INPUT", _INVALID_CONTENT_LENGTH_DETAIL)
        except BodyLimitExceededError:
            computations_counter.add(1, {"operator": operator, "status": "error"})
            return _error_response(413, "PAYLOAD_TOO_LARGE", _PAYLOAD_TOO_LARGE_DETAIL)

        try:
            raw_payload = json.loads(raw_body)
        except json.JSONDecodeError:
            computations_counter.add(1, {"operator": operator, "status": "error"})
            return _error_response(400, "INVALID_INPUT", _BAD_JSON_DETAIL)

        if not isinstance(raw_payload, dict):
            computations_counter.add(1, {"operator": operator, "status": "error"})
            return _error_response(422, "INVALID_INPUT", _FIELDS_DETAIL)
        payload = cast(dict[str, object], raw_payload)
        if frozenset(payload) != _EXPECTED_FIELDS:
            computations_counter.add(1, {"operator": operator, "status": "error"})
            return _error_response(422, "INVALID_INPUT", _FIELDS_DETAIL)

        start = time.perf_counter()
        with tracer.start_as_current_span(
            "calculator.compute",
            attributes={
                "calculation.operator": operator,
                "calculation.service": service_name,
            },
        ):
            try:
                operand_a = parse_operand(payload["operand_a"])
                operand_b = parse_operand(payload["operand_b"])
            except ValueError:
                duration_histogram.record((time.perf_counter() - start) * 1000)
                computations_counter.add(1, {"operator": operator, "status": "error"})
                return _error_response(422, "INVALID_INPUT", _INVALID_OPERAND_DETAIL)

            try:
                result = compute_result(operand_a, operator, operand_b)
            except ValueError:
                duration_histogram.record((time.perf_counter() - start) * 1000)
                computations_counter.add(1, {"operator": operator, "status": "error"})
                return _error_response(422, "DIVISION_BY_ZERO", _DIVISION_BY_ZERO_DETAIL)

        duration_histogram.record((time.perf_counter() - start) * 1000)
        computations_counter.add(1, {"operator": operator, "status": "ok"})
        return JSONResponse({"result": format_decimal_fixed(result)})

    return app
