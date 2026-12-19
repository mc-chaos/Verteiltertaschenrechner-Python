#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_otel_helpers.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""Unit-Tests für die OpenTelemetry-Helfer und das TCP-Relay."""

import asyncio
import logging
import re
from collections.abc import Callable
from typing import Any, cast

import grpc
import pytest
from opentelemetry import trace
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.trace import TracerProvider

from services.shared.db_pool import reset_stateless_pg_connection
from services.shared.otel import (
    AsyncTcpRelay,
    OtelStdlibLoggingHandler,
    configure_otel,
    configure_otel_logs,
    configure_otel_metrics,
    current_traceparent,
    ensure_otel_log_handler,
    span_link_from_traceparent,
    sql_with_traceparent,
)

_TRACEPARENT_PATTERN = re.compile(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")
_REMOTE_TRACEPARENT = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"


def test_configure_otel_returns_provider_with_service_name() -> None:
    """configure_otel setzt den Service-Namen als Resource-Attribut."""
    provider = configure_otel("calculator-unit-test", None, enable_export=False)
    try:
        attributes = provider.resource.attributes
        assert attributes["service.name"] == "calculator-unit-test"
    finally:
        provider.shutdown()


def test_current_traceparent_is_empty_without_active_span() -> None:
    """Ohne aktiven Span wird kein traceparent erzeugt."""
    configure_otel("calculator-unit-test", None, enable_export=False)
    assert current_traceparent() == ""


def test_current_traceparent_serializes_active_span() -> None:
    """Innerhalb eines aktiven Spans entsteht ein gültiger W3C-traceparent."""
    configure_otel("calculator-unit-test", None, enable_export=False)
    tracer = trace.get_tracer("test")
    with tracer.start_as_current_span("unit-test-span"):
        traceparent = current_traceparent()
    assert _TRACEPARENT_PATTERN.match(traceparent)
    assert traceparent.split("-")[1] != "0" * 32


def test_span_link_from_valid_traceparent() -> None:
    """Ein gültiger traceparent erzeugt genau einen Span-Link."""
    links = span_link_from_traceparent(_REMOTE_TRACEPARENT)
    assert len(links) == 1
    assert format(links[0].context.trace_id, "032x") == "4bf92f3577b34da6a3ce929d0e0e4736"
    assert format(links[0].context.span_id, "016x") == "00f067aa0ba902b7"


def test_span_link_from_invalid_traceparent_is_empty() -> None:
    """Ungültige oder leere traceparent-Werte erzeugen keinen Link."""
    assert span_link_from_traceparent("ungueltig") == []
    assert span_link_from_traceparent("") == []


async def test_async_tcp_relay_forwards_bidirectionally() -> None:
    """Das Relay leitet Bytes in beide Richtungen über localhost weiter."""

    async def echo_handler(
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            while data := await reader.read(1024):
                writer.write(data)
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    echo_server = await asyncio.start_server(echo_handler, "localhost", 0)
    echo_socket = echo_server.sockets
    assert echo_socket is not None
    echo_port = int(echo_socket[0].getsockname()[1])

    relay = AsyncTcpRelay()
    await relay.start("localhost", 0, "localhost", echo_port)
    try:
        assert relay.bound_port > 0
        reader, writer = await asyncio.open_connection("localhost", relay.bound_port)
        try:
            writer.write(b"hallo-relay")
            await writer.drain()
            response = await asyncio.wait_for(reader.readexactly(11), timeout=5)
            assert response == b"hallo-relay"
        finally:
            writer.close()
            await writer.wait_closed()
    finally:
        await relay.stop()
        echo_server.close()
        await echo_server.wait_closed()


async def test_async_tcp_relay_stop_is_idempotent() -> None:
    """stop() kann ohne laufenden Server gefahrlos mehrfach aufgerufen werden."""
    relay = AsyncTcpRelay()
    await relay.stop()
    await relay.stop()
    assert relay.bound_port == 0


class _FakePooledConnection:
    """Minimaler asyncpg-Verbindungsersatz für den Reset-Callback."""

    def __init__(self, *, in_transaction: bool) -> None:
        """Speichert den Transaktionszustand und das SQL-Protokoll.

        Args:
            in_transaction: Ob ``is_in_transaction`` ``True`` liefern soll.
        """
        self._in_transaction = in_transaction
        self.executed: list[str] = []

    def is_in_transaction(self) -> bool:
        """Liefert den konfigurierten Transaktionszustand."""
        return self._in_transaction

    async def execute(self, query: str) -> None:
        """Protokolliert jedes ausgeführte SQL-Statement."""
        self.executed.append(query)


async def test_reset_stateless_pg_connection_skips_round_trip_without_transaction() -> None:
    """Ohne offene Transaktion löst der Reset-Callback keinerlei SQL aus."""
    connection = _FakePooledConnection(in_transaction=False)

    await reset_stateless_pg_connection(connection)

    assert connection.executed == []


async def test_reset_stateless_pg_connection_rolls_back_open_transaction() -> None:
    """Bei offener Transaktion führt der Reset-Callback genau ``ROLLBACK;`` aus."""
    connection = _FakePooledConnection(in_transaction=True)

    await reset_stateless_pg_connection(connection)

    assert connection.executed == ["ROLLBACK;"]


def test_tracer_provider_type_is_sdk_provider() -> None:
    """configure_otel liefert einen SDK-TracerProvider."""
    provider = configure_otel("calculator-unit-test", None, enable_export=False)
    try:
        assert isinstance(provider, TracerProvider)
    finally:
        provider.shutdown()


def test_configure_otel_metrics_returns_provider_with_service_name() -> None:
    """configure_otel_metrics setzt den Service-Namen als Resource-Attribut."""
    provider = configure_otel_metrics("calculator-unit-test", None, enable_export=False)
    try:
        assert isinstance(provider, MeterProvider)
        config = cast(Any, provider)._sdk_config
        assert config.resource.attributes["service.name"] == "calculator-unit-test"
    finally:
        provider.shutdown()


def test_configure_otel_logs_returns_provider_with_service_name() -> None:
    """configure_otel_logs setzt den Service-Namen als Resource-Attribut."""
    provider = configure_otel_logs("calculator-unit-test", None, enable_export=False)
    try:
        assert isinstance(provider, LoggerProvider)
        assert provider.resource.attributes["service.name"] == "calculator-unit-test"
    finally:
        provider.shutdown()


def test_sql_with_traceparent_without_span_is_unchanged() -> None:
    """Ohne aktiven Span bleibt das SQL unverändert."""
    configure_otel("calculator-unit-test", None, enable_export=False)
    assert sql_with_traceparent("SELECT 1") == "SELECT 1"


def test_sql_with_traceparent_formats_sqlcommenter() -> None:
    """Im aktiven Span wird der SQLCommenter-Kommentar vorangestellt."""
    provider = configure_otel("calculator-unit-test", None, enable_export=False)
    try:
        tracer = provider.get_tracer("test")
        with tracer.start_as_current_span("sql-span"):
            sql = sql_with_traceparent("SELECT 1")
    finally:
        provider.shutdown()

    assert sql.startswith("/*traceparent='00-")
    assert sql.endswith("*/ SELECT 1")


def test_stdlib_logging_handler_emits_trace_correlated_record() -> None:
    """Der Handler übernimmt Trace-/Span-ID aus dem aktiven OTel-Kontext."""
    log_exporter = InMemoryLogRecordExporter()
    logger_provider = LoggerProvider()
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    tracer_provider = TracerProvider()
    handler = OtelStdlibLoggingHandler(logger_provider)
    handler.setFormatter(logging.Formatter("%(message)s"))
    test_logger = logging.getLogger("calculator.unit.log-bridge")
    test_logger.handlers = [handler]
    test_logger.setLevel(logging.INFO)
    test_logger.propagate = False
    try:
        with tracer_provider.get_tracer("test").start_as_current_span("log-span"):
            test_logger.info("Hallo Log-Bridge")
        records = [entry.log_record for entry in log_exporter.get_finished_logs()]
    finally:
        tracer_provider.shutdown()
        logger_provider.shutdown()

    assert len(records) == 1
    record = records[0]
    assert record.body == "Hallo Log-Bridge"
    assert record.severity_number == SeverityNumber.INFO
    assert record.severity_text == "INFO"
    assert record.trace_id != 0
    assert record.span_id != 0
    assert record.attributes is not None
    assert record.attributes["logger.name"] == "calculator.unit.log-bridge"
    assert cast(int, record.attributes["code.lineno"]) > 0


def test_ensure_otel_log_handler_attaches_once_and_updates_provider() -> None:
    """Der geteilte Helfer hängt höchstens einen Handler an und aktualisiert ihn."""
    logger_name = "calculator.unit.shared-log-handler"
    test_logger = logging.getLogger(logger_name)
    original_handlers = list(test_logger.handlers)
    original_level = test_logger.level
    first_provider = LoggerProvider()
    second_provider = LoggerProvider()
    log_exporter = InMemoryLogRecordExporter()
    second_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    test_logger.handlers = []
    try:
        first_logger = ensure_otel_log_handler(logger_name, first_provider)
        second_logger = ensure_otel_log_handler(logger_name, second_provider)
        test_logger.info("Hallo geteilter Handler")
        records = [entry.log_record for entry in log_exporter.get_finished_logs()]
        handlers = [
            handler
            for handler in test_logger.handlers
            if isinstance(handler, OtelStdlibLoggingHandler)
        ]
        level = test_logger.level
    finally:
        test_logger.handlers = original_handlers
        test_logger.setLevel(original_level)
        first_provider.shutdown()
        second_provider.shutdown()

    assert first_logger is test_logger
    assert second_logger is test_logger
    assert len(handlers) == 1
    assert level == logging.INFO
    assert len(records) == 1
    assert records[0].body == "Hallo geteilter Handler"


def _recording_exporter(recorded: list[dict[str, Any]]) -> type[Any]:
    """Erzeugt eine Exporter-Klasse, die ihre Konstruktorargumente protokolliert."""

    class RecordingExporter:
        """Minimaler Exporter-Ersatz ohne Netzzugriff."""

        def __init__(self, **kwargs: Any) -> None:
            """Speichert die übergebenen Konstruktorargumente."""
            recorded.append(kwargs)
            self._preferred_temporality: dict[type, Any] = {}
            self._preferred_aggregation: dict[type, Any] = {}

        def export(self, data: Any) -> int:
            """Meldet Erfolg, ohne Daten zu senden."""
            return 0

        def force_flush(self, timeout_millis: int = 30000) -> bool:
            """Meldet, dass nichts zu spülen ist."""
            return True

        def shutdown(self, timeout: float | None = None) -> None:
            """Beendet den Exporter ohne Ressourcen."""

    return RecordingExporter


def test_configure_otel_without_credentials_omits_span_exporter_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne credentials erhält der Span-Exporter kein credentials-Argument."""
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPSpanExporter", _recording_exporter(recorded))
    provider = configure_otel("calculator-unit-test", "http://localhost:4317")
    try:
        assert len(recorded) == 1
        assert recorded[0].get("credentials") is None
    finally:
        provider.shutdown()


def test_configure_otel_passes_credentials_to_span_exporter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mit credentials wird genau dieses Objekt an den Span-Exporter übergeben."""
    credentials = grpc.local_channel_credentials()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPSpanExporter", _recording_exporter(recorded))
    provider = cast(Callable[..., Any], configure_otel)(
        "calculator-unit-test",
        "http://localhost:4317",
        credentials=credentials,
    )
    try:
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is credentials
    finally:
        provider.shutdown()


def test_configure_otel_metrics_without_credentials_omits_metric_exporter_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne credentials erhält der Metrik-Exporter kein credentials-Argument."""
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPMetricExporter", _recording_exporter(recorded))
    provider = configure_otel_metrics("calculator-unit-test", "http://localhost:4317")
    try:
        assert len(recorded) == 1
        assert recorded[0].get("credentials") is None
    finally:
        provider.shutdown()


def test_configure_otel_metrics_passes_credentials_to_metric_exporter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mit credentials wird genau dieses Objekt an den Metrik-Exporter übergeben."""
    credentials = grpc.local_channel_credentials()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPMetricExporter", _recording_exporter(recorded))
    provider = cast(Callable[..., Any], configure_otel_metrics)(
        "calculator-unit-test",
        "http://localhost:4317",
        credentials=credentials,
    )
    try:
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is credentials
    finally:
        provider.shutdown()


def test_configure_otel_logs_without_credentials_omits_log_exporter_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne credentials erhält der Log-Exporter kein credentials-Argument."""
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPLogExporter", _recording_exporter(recorded))
    provider = configure_otel_logs("calculator-unit-test", "http://localhost:4317")
    try:
        assert len(recorded) == 1
        assert recorded[0].get("credentials") is None
    finally:
        provider.shutdown()


def test_configure_otel_logs_passes_credentials_to_log_exporter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mit credentials wird genau dieses Objekt an den Log-Exporter übergeben."""
    credentials = grpc.local_channel_credentials()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPLogExporter", _recording_exporter(recorded))
    provider = cast(Callable[..., Any], configure_otel_logs)(
        "calculator-unit-test",
        "http://localhost:4317",
        credentials=credentials,
    )
    try:
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is credentials
    finally:
        provider.shutdown()


def test_configure_otel_skips_span_exporter_without_export_or_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Exportfreigabe oder Endpunkt entsteht kein Span-Exporter."""
    credentials = grpc.local_channel_credentials()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPSpanExporter", _recording_exporter(recorded))
    configure_with_credentials = cast(Callable[..., Any], configure_otel)
    disabled = configure_with_credentials(
        "calculator-unit-test",
        "http://localhost:4317",
        enable_export=False,
        credentials=credentials,
    )
    without_endpoint = configure_with_credentials(
        "calculator-unit-test",
        None,
        credentials=credentials,
    )
    disabled.shutdown()
    without_endpoint.shutdown()
    assert recorded == []


def test_configure_otel_metrics_skips_metric_exporter_without_export_or_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Exportfreigabe oder Endpunkt entsteht kein Metrik-Exporter."""
    credentials = grpc.local_channel_credentials()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPMetricExporter", _recording_exporter(recorded))
    configure_with_credentials = cast(Callable[..., Any], configure_otel_metrics)
    disabled = configure_with_credentials(
        "calculator-unit-test",
        "http://localhost:4317",
        enable_export=False,
        credentials=credentials,
    )
    without_endpoint = configure_with_credentials(
        "calculator-unit-test",
        None,
        credentials=credentials,
    )
    disabled.shutdown()
    without_endpoint.shutdown()
    assert recorded == []


def test_configure_otel_logs_skips_log_exporter_without_export_or_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Exportfreigabe oder Endpunkt entsteht kein Log-Exporter."""
    credentials = grpc.local_channel_credentials()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr("services.shared.otel.OTLPLogExporter", _recording_exporter(recorded))
    configure_with_credentials = cast(Callable[..., Any], configure_otel_logs)
    disabled = configure_with_credentials(
        "calculator-unit-test",
        "http://localhost:4317",
        enable_export=False,
        credentials=credentials,
    )
    without_endpoint = configure_with_credentials(
        "calculator-unit-test",
        None,
        credentials=credentials,
    )
    disabled.shutdown()
    without_endpoint.shutdown()
    assert recorded == []


def _credentials_lookup(calls: list[str], result: object) -> Callable[[], object]:
    """Erzeugt eine ``credentials_from_env``-Attrappe mit Aufrufprotokoll."""

    def lookup() -> object:
        calls.append("credentials_from_env")
        return result

    return lookup


def test_configure_otel_resolves_span_exporter_credentials_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fehlende credentials werden für den Span-Exporter aus der Umgebung aufgelöst."""
    env_credentials = object()
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, env_credentials),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPSpanExporter", _recording_exporter(recorded))
    provider = configure_otel("calculator-unit-test", "http://localhost:4317")
    try:
        assert calls == ["credentials_from_env"]
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is env_credentials
        assert recorded[0]["insecure"] is False
    finally:
        provider.shutdown()


def test_configure_otel_prefers_explicit_span_credentials_over_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explizit übergebene credentials gewinnen gegen die Umgebungsauflösung."""
    explicit_credentials = object()
    env_credentials = object()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup([], env_credentials),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPSpanExporter", _recording_exporter(recorded))
    provider = cast(Callable[..., Any], configure_otel)(
        "calculator-unit-test",
        "http://localhost:4317",
        credentials=explicit_credentials,
    )
    try:
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is explicit_credentials
    finally:
        provider.shutdown()


def test_configure_otel_span_exporter_stays_insecure_without_env_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne OTLP-Auth-Konfiguration bleibt der Span-Exporter ungesichert."""
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, None),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPSpanExporter", _recording_exporter(recorded))
    provider = configure_otel("calculator-unit-test", "http://localhost:4317")
    try:
        assert calls == ["credentials_from_env"]
        assert len(recorded) == 1
        assert "credentials" not in recorded[0]
        assert recorded[0]["insecure"] is True
    finally:
        provider.shutdown()


def test_configure_otel_skips_span_credentials_lookup_without_export_or_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Exportfreigabe oder Endpunkt wird keine Umgebungsauflösung angestoßen."""
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, object()),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPSpanExporter", _recording_exporter(recorded))
    disabled = configure_otel("calculator-unit-test", "http://localhost:4317", enable_export=False)
    without_endpoint = configure_otel("calculator-unit-test", None)
    disabled.shutdown()
    without_endpoint.shutdown()
    assert calls == []
    assert recorded == []


def test_configure_otel_metrics_resolves_metric_exporter_credentials_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fehlende credentials werden für den Metrik-Exporter aus der Umgebung aufgelöst."""
    env_credentials = object()
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, env_credentials),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPMetricExporter", _recording_exporter(recorded))
    provider = configure_otel_metrics("calculator-unit-test", "http://localhost:4317")
    try:
        assert calls == ["credentials_from_env"]
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is env_credentials
        assert recorded[0]["insecure"] is False
    finally:
        provider.shutdown()


def test_configure_otel_metrics_prefers_explicit_metric_credentials_over_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explizit übergebene credentials gewinnen gegen die Umgebungsauflösung."""
    explicit_credentials = object()
    env_credentials = object()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup([], env_credentials),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPMetricExporter", _recording_exporter(recorded))
    provider = cast(Callable[..., Any], configure_otel_metrics)(
        "calculator-unit-test",
        "http://localhost:4317",
        credentials=explicit_credentials,
    )
    try:
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is explicit_credentials
    finally:
        provider.shutdown()


def test_configure_otel_metrics_metric_exporter_stays_insecure_without_env_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne OTLP-Auth-Konfiguration bleibt der Metrik-Exporter ungesichert."""
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, None),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPMetricExporter", _recording_exporter(recorded))
    provider = configure_otel_metrics("calculator-unit-test", "http://localhost:4317")
    try:
        assert calls == ["credentials_from_env"]
        assert len(recorded) == 1
        assert "credentials" not in recorded[0]
        assert recorded[0]["insecure"] is True
    finally:
        provider.shutdown()


def test_configure_otel_metrics_skips_metric_credentials_lookup_without_export_or_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Exportfreigabe oder Endpunkt wird keine Umgebungsauflösung angestoßen."""
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, object()),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPMetricExporter", _recording_exporter(recorded))
    disabled = configure_otel_metrics(
        "calculator-unit-test",
        "http://localhost:4317",
        enable_export=False,
    )
    without_endpoint = configure_otel_metrics("calculator-unit-test", None)
    disabled.shutdown()
    without_endpoint.shutdown()
    assert calls == []
    assert recorded == []


def test_configure_otel_logs_resolves_log_exporter_credentials_from_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fehlende credentials werden für den Log-Exporter aus der Umgebung aufgelöst."""
    env_credentials = object()
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, env_credentials),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPLogExporter", _recording_exporter(recorded))
    provider = configure_otel_logs("calculator-unit-test", "http://localhost:4317")
    try:
        assert calls == ["credentials_from_env"]
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is env_credentials
        assert recorded[0]["insecure"] is False
    finally:
        provider.shutdown()


def test_configure_otel_logs_prefers_explicit_log_credentials_over_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Explizit übergebene credentials gewinnen gegen die Umgebungsauflösung."""
    explicit_credentials = object()
    env_credentials = object()
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup([], env_credentials),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPLogExporter", _recording_exporter(recorded))
    provider = cast(Callable[..., Any], configure_otel_logs)(
        "calculator-unit-test",
        "http://localhost:4317",
        credentials=explicit_credentials,
    )
    try:
        assert len(recorded) == 1
        assert recorded[0]["credentials"] is explicit_credentials
    finally:
        provider.shutdown()


def test_configure_otel_logs_log_exporter_stays_insecure_without_env_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne OTLP-Auth-Konfiguration bleibt der Log-Exporter ungesichert."""
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, None),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPLogExporter", _recording_exporter(recorded))
    provider = configure_otel_logs("calculator-unit-test", "http://localhost:4317")
    try:
        assert calls == ["credentials_from_env"]
        assert len(recorded) == 1
        assert "credentials" not in recorded[0]
        assert recorded[0]["insecure"] is True
    finally:
        provider.shutdown()


def test_configure_otel_logs_skips_log_credentials_lookup_without_export_or_endpoint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ohne Exportfreigabe oder Endpunkt wird keine Umgebungsauflösung angestoßen."""
    calls: list[str] = []
    recorded: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "services.shared.otel.credentials_from_env",
        _credentials_lookup(calls, object()),
        raising=False,
    )
    monkeypatch.setattr("services.shared.otel.OTLPLogExporter", _recording_exporter(recorded))
    disabled = configure_otel_logs(
        "calculator-unit-test",
        "http://localhost:4317",
        enable_export=False,
    )
    without_endpoint = configure_otel_logs("calculator-unit-test", None)
    disabled.shutdown()
    without_endpoint.shutdown()
    assert calls == []
    assert recorded == []
