#!/usr/bin/env python3
# Linting: ruff check services/shared/otel.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""OpenTelemetry-Konfiguration, W3C-Trace-Kontext und asynchrones TCP-Relay."""

import asyncio
import logging
import os
import re
import socket
import time
from contextlib import suppress
from typing import Any

import grpc
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    MetricReader,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Link, ProxyTracerProvider
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

from services.shared.otlp_auth import credentials_from_env

_BUFFER_SIZE = 65536
_DEFAULT_METRIC_EXPORT_INTERVAL_MILLIS = 5000
_DEPLOYMENT_ENVIRONMENT_ENV = "DEPLOYMENT_ENVIRONMENT"
_DEFAULT_DEPLOYMENT_ENVIRONMENT = "local"

_SEVERITY_BY_LEVEL: dict[int, SeverityNumber] = {
    logging.DEBUG: SeverityNumber.DEBUG,
    logging.INFO: SeverityNumber.INFO,
    logging.WARNING: SeverityNumber.WARN,
    logging.ERROR: SeverityNumber.ERROR,
    logging.CRITICAL: SeverityNumber.FATAL,
}


def _resource(service_name: str) -> Resource:
    """Erzeugt die OTel-Resource eines Dienstes.

    Neben ``service.name`` wird ``deployment.environment`` gesetzt. Der Wert
    kommt aus der Umgebungsvariable ``DEPLOYMENT_ENVIRONMENT`` (Default
    ``local``), damit Telemetrie lokaler Läufe und späterer Umgebungen
    unterscheidbar bleibt. Bewusst keine Resource-Zuordnung für die
    Infrastruktur-Metriken des Collectors (PostgreSQL, Redis, Nginx): Diese
    Metriken entstehen nicht hier; die Lücke ist in
    ``services/otel/otel-collector-config.yaml`` dokumentiert.

    Args:
        service_name: Wert für das Resource-Attribut ``service.name``.

    Returns:
        Die zusammengesetzte Resource für Provider und Exporter.
    """
    return Resource.create(
        {
            "service.name": service_name,
            "deployment.environment": os.environ.get(
                _DEPLOYMENT_ENVIRONMENT_ENV,
                _DEFAULT_DEPLOYMENT_ENVIRONMENT,
            ),
        }
    )


def _exporter_security_kwargs(
    credentials: grpc.ChannelCredentials | None,
) -> dict[str, Any]:
    """Löst die Sicherheitsargumente für einen OTLP/gRPC-Exporter auf.

    Explizit übergebene Credentials haben Vorrang. Ohne sie werden die
    Credentials aus der Umgebungskonfiguration beschafft; ist dort nichts
    konfiguriert, bleibt der Kanal ungesichert.

    Args:
        credentials: Explizit übergebene Channel-Credentials oder ``None``.

    Returns:
        Keyword-Argumente für den Exporter: ``insecure=True`` ohne
        Credentials, sonst ``insecure=False`` samt ``credentials``.
    """
    resolved = credentials if credentials is not None else credentials_from_env()
    if resolved is None:
        return {"insecure": True}
    return {"insecure": False, "credentials": resolved}


def configure_otel(
    service_name: str,
    otlp_grpc_endpoint: str | None,
    enable_export: bool = True,
    credentials: grpc.ChannelCredentials | None = None,
) -> TracerProvider:
    """Konfiguriert einen SDK-TracerProvider mit optionalem OTLP/gRPC-Export.

    Args:
        service_name: Wert für das Resource-Attribut ``service.name``.
        otlp_grpc_endpoint: OTLP/gRPC-Ziel; ``None`` deaktiviert den Export.
        enable_export: Schaltet den Batch-Export bei gesetztem Endpunkt frei.
        credentials: Optionale gRPC-Channel-Credentials für einen sicheren
            Export; ``None`` löst sie aus der Umgebungskonfiguration auf.

    Returns:
        Der konfigurierte, aufruferseitig herunterzufahrende Provider.
    """
    provider = TracerProvider(resource=_resource(service_name))
    if enable_export and otlp_grpc_endpoint:
        exporter = OTLPSpanExporter(
            endpoint=otlp_grpc_endpoint,
            **_exporter_security_kwargs(credentials),
        )
        provider.add_span_processor(BatchSpanProcessor(exporter))
    if isinstance(trace.get_tracer_provider(), ProxyTracerProvider):
        trace.set_tracer_provider(provider)
    return provider


def configure_otel_metrics(
    service_name: str,
    otlp_grpc_endpoint: str | None,
    enable_export: bool = True,
    export_interval_millis: int = _DEFAULT_METRIC_EXPORT_INTERVAL_MILLIS,
    credentials: grpc.ChannelCredentials | None = None,
) -> MeterProvider:
    """Konfiguriert einen SDK-MeterProvider mit optionalem OTLP/gRPC-Export.

    Args:
        service_name: Wert für das Resource-Attribut ``service.name``.
        otlp_grpc_endpoint: OTLP/gRPC-Ziel; ``None`` deaktiviert den Export.
        enable_export: Schaltet den periodischen Export bei gesetztem Ziel frei.
        export_interval_millis: Exportintervall in Millisekunden.
        credentials: Optionale gRPC-Channel-Credentials für einen sicheren
            Export; ``None`` löst sie aus der Umgebungskonfiguration auf.

    Returns:
        Der konfigurierte, aufruferseitig herunterzufahrende Provider.
    """
    readers: list[MetricReader] = []
    if enable_export and otlp_grpc_endpoint:
        exporter = OTLPMetricExporter(
            endpoint=otlp_grpc_endpoint,
            **_exporter_security_kwargs(credentials),
        )
        readers.append(
            PeriodicExportingMetricReader(
                exporter,
                export_interval_millis=export_interval_millis,
            )
        )
    return MeterProvider(
        metric_readers=readers,
        resource=_resource(service_name),
    )


def configure_otel_logs(
    service_name: str,
    otlp_grpc_endpoint: str | None,
    enable_export: bool = True,
    credentials: grpc.ChannelCredentials | None = None,
) -> LoggerProvider:
    """Konfiguriert einen SDK-LoggerProvider mit optionalem OTLP/gRPC-Export.

    Args:
        service_name: Wert für das Resource-Attribut ``service.name``.
        otlp_grpc_endpoint: OTLP/gRPC-Ziel; ``None`` deaktiviert den Export.
        enable_export: Schaltet den Batch-Export bei gesetztem Ziel frei.
        credentials: Optionale gRPC-Channel-Credentials für einen sicheren
            Export; ``None`` löst sie aus der Umgebungskonfiguration auf.

    Returns:
        Der konfigurierte, aufruferseitig herunterzufahrende Provider.
    """
    provider = LoggerProvider(resource=_resource(service_name))
    if enable_export and otlp_grpc_endpoint:
        exporter = OTLPLogExporter(
            endpoint=otlp_grpc_endpoint,
            **_exporter_security_kwargs(credentials),
        )
        provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
    return provider


class OtelStdlibLoggingHandler(logging.Handler):
    """Brückt Python-``logging``-Records in korrelierte OTLP-LogRecords.

    Der Handler übernimmt den beim Emittieren aktiven OpenTelemetry-Kontext,
    sodass Trace- und Span-ID automatisch an jedes LogRecord angehängt werden.
    """

    def __init__(
        self,
        logger_provider: LoggerProvider,
        level: int = logging.NOTSET,
    ) -> None:
        """Speichert den Ziel-LoggerProvider.

        Args:
            logger_provider: Provider, an den die Records weitergereicht werden.
            level: Minimaler Log-Level des Handlers.
        """
        super().__init__(level)
        self._logger_provider = logger_provider

    def set_logger_provider(self, logger_provider: LoggerProvider) -> None:
        """Aktualisiert den Ziel-Provider ohne einen zweiten Handler zu erzeugen."""
        self._logger_provider = logger_provider

    def emit(self, record: logging.LogRecord) -> None:
        """Wandelt einen ``logging.LogRecord`` in ein OTLP-LogRecord um.

        Args:
            record: Standard-Python-LogRecord aus ``logging``.
        """
        try:
            timestamp_ns = int(record.created * 1_000_000_000)
            severity = _SEVERITY_BY_LEVEL.get(record.levelno, SeverityNumber.INFO)
            self._logger_provider.get_logger(record.name).emit(
                timestamp=timestamp_ns,
                observed_timestamp=time.time_ns(),
                context=otel_context.get_current(),
                severity_number=severity,
                severity_text=record.levelname,
                body=self.format(record),
                attributes={
                    "code.function": record.funcName,
                    "code.lineno": record.lineno,
                    "logger.name": record.name,
                },
            )
        except Exception:
            self.handleError(record)


def ensure_otel_log_handler(
    logger_name: str,
    logger_provider: LoggerProvider,
) -> logging.Logger:
    """Hängt den OTel-Bridge-Handler höchstens einmal an einen Logger.

    Args:
        logger_name: Name des zu konfigurierenden ``logging``-Loggers.
        logger_provider: Ziel-Provider für die korrelierten LogRecords.

    Returns:
        Der konfigurierte Logger mit Level ``INFO``.
    """
    logger = logging.getLogger(logger_name)
    existing = next(
        (handler for handler in logger.handlers if isinstance(handler, OtelStdlibLoggingHandler)),
        None,
    )
    if existing is None:
        logger.addHandler(OtelStdlibLoggingHandler(logger_provider))
    else:
        existing.set_logger_provider(logger_provider)
    logger.setLevel(logging.INFO)
    return logger


_TRACEPARENT_PATTERN = re.compile(r"^[0-9a-f]{2}-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")


def sql_with_traceparent(sql: str) -> str:
    """Ergänzt SQL um einen SQLCommenter-``traceparent``-Kommentar.

    Der Kommentar wird von ``pg_otel`` in PostgreSQL 16 nativ ausgewertet.

    Args:
        sql: Auszuführendes SQL-Statement.

    Returns:
        Das Statement mit vorangestelltem SQLCommenter-Kommentar oder
        unverändert, wenn kein gültiger aktiver Trace-Kontext vorliegt.
    """
    traceparent = current_traceparent()
    if traceparent and _TRACEPARENT_PATTERN.fullmatch(traceparent):
        return f"/*traceparent='{traceparent}'*/ {sql}"
    return sql


def current_traceparent() -> str:
    """Serialisiert den aktiven W3C-Trace-Kontext als ``traceparent``-Header.

    Returns:
        Der ``traceparent``-Wert oder ein leerer String ohne aktiven Span.
    """
    carrier: dict[str, str] = {}
    TraceContextTextMapPropagator().inject(carrier)
    return carrier.get("traceparent", "")


def span_link_from_traceparent(traceparent: str) -> list[Link]:
    """Erzeugt einen OTel-Span-Link aus einem gespeicherten ``traceparent``.

    Args:
        traceparent: W3C-``traceparent``-Headerwert aus dem MQ-Payload.

    Returns:
        Liste mit genau einem ``Link`` bei gültigem Kontext, sonst leer.
    """
    if not traceparent:
        return []
    context = TraceContextTextMapPropagator().extract({"traceparent": traceparent})
    span_context = trace.get_current_span(context).get_span_context()
    if not span_context.is_valid:
        return []
    return [Link(span_context)]


def _resolve_listen_target(host: str, port: int) -> tuple[str, int, socket.AddressFamily]:
    """Löst einen Listen-Host auf genau eine Adresse auf.

    Das verhindert, dass ein Port ``0`` für mehrere Address-Families
    unterschiedliche, aber nicht kommunizierte Ephemeral-Ports erhält.

    Args:
        host: Aufzulösender Listen-Host, z. B. ``localhost``.
        port: Listen-Port, ggf. ``0`` für einen Ephemeral-Port.

    Returns:
        Adresse, Port und Address-Family für ``asyncio.start_server``.

    Raises:
        RuntimeError: Wenn der Host nicht auflösbar ist.
    """
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, flags=socket.AI_PASSIVE)
    if not infos:
        raise RuntimeError(f"Listen-Host {host!r} ist nicht auflösbar.")
    family, _, _, _, sockaddr = infos[0]
    address = sockaddr[0]
    resolved_port = sockaddr[1]
    if not isinstance(address, str) or not isinstance(resolved_port, int):
        raise RuntimeError(f"Listen-Host {host!r} liefert eine unerwartete Adresse.")
    return address, resolved_port, socket.AddressFamily(family)


class AsyncTcpRelay:
    """Bidirektionales TCP-Relay für den lokalen OTLP/gRPC-Pfad.

    Der Relay lauscht auf ``listen_host``/``listen_port`` und leitet jede
    Verbindung transparent an ``target_host``/``target_port`` weiter. Mit
    ``listen_port = 0`` wird ein Ephemeral-Port vergeben, der über
    :attr:`bound_port` abgefragt werden kann.
    """

    def __init__(self) -> None:
        """Initialisiert das Relay ohne laufenden Server."""
        self._server: asyncio.AbstractServer | None = None
        self._handler_tasks: set[asyncio.Task[None]] = set()
        self._pump_tasks: set[asyncio.Task[None]] = set()
        self._writers: set[asyncio.StreamWriter] = set()
        self._target_host = ""
        self._target_port = 0
        self._bound_port = 0

    @property
    def bound_port(self) -> int:
        """Tatsächlich gebundener Listen-Port (``0``, wenn nicht gestartet)."""
        return self._bound_port

    async def start(
        self,
        listen_host: str,
        listen_port: int,
        target_host: str,
        target_port: int,
    ) -> None:
        """Startet den Relay-Server und speichert das Weiterleitungsziel.

        Args:
            listen_host: Host, auf dem gelauscht wird.
            listen_port: Listen-Port; ``0`` wählt einen freien Port.
            target_host: Ziel-Host für eingehende Verbindungen.
            target_port: Ziel-Port für eingehende Verbindungen.

        Raises:
            RuntimeError: Wenn der Relay bereits läuft.
        """
        if self._server is not None:
            raise RuntimeError("Das TCP-Relay läuft bereits.")
        address, port, family = _resolve_listen_target(listen_host, listen_port)
        self._target_host = target_host
        self._target_port = target_port
        self._server = await asyncio.start_server(
            self._on_client_connected,
            address,
            port,
            family=family,
        )
        sockets = self._server.sockets
        if not sockets:
            await self.stop()
            raise RuntimeError("Das TCP-Relay hat keinen Socket gebunden.")
        sockname = sockets[0].getsockname()
        bound_port = sockname[1]
        if not isinstance(bound_port, int):
            await self.stop()
            raise RuntimeError("Der gebundene Port ist nicht ermittelbar.")
        self._bound_port = bound_port

    async def stop(self) -> None:
        """Beendet Server, Client-Verbindungen und alle Pump-Tasks sauber."""
        server = self._server
        self._server = None
        if server is not None:
            server.close()
            await server.wait_closed()
        for writer in list(self._writers):
            writer.close()
        tasks = [*self._handler_tasks, *self._pump_tasks]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        for writer in list(self._writers):
            with suppress(ConnectionError, OSError):
                await writer.wait_closed()
        self._writers.clear()
        self._handler_tasks.clear()
        self._pump_tasks.clear()
        self._bound_port = 0

    def _on_client_connected(
        self,
        client_reader: asyncio.StreamReader,
        client_writer: asyncio.StreamWriter,
    ) -> None:
        """Nimmt eine Client-Verbindung an und startet die Weiterleitung."""
        task = asyncio.create_task(self._handle_client(client_reader, client_writer))
        self._handler_tasks.add(task)
        task.add_done_callback(self._handler_tasks.discard)

    async def _handle_client(
        self,
        client_reader: asyncio.StreamReader,
        client_writer: asyncio.StreamWriter,
    ) -> None:
        """Öffnet die Zielverbindung und pumpt Bytes in beide Richtungen."""
        try:
            target_reader, target_writer = await asyncio.open_connection(
                self._target_host,
                self._target_port,
            )
        except OSError:
            client_writer.close()
            with suppress(ConnectionError, OSError):
                await client_writer.wait_closed()
            return

        self._writers.update((client_writer, target_writer))
        tasks = [
            asyncio.create_task(self._pump(client_reader, target_writer)),
            asyncio.create_task(self._pump(target_reader, client_writer)),
        ]
        self._pump_tasks.update(tasks)
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self._pump_tasks.difference_update(tasks)
            for writer in (client_writer, target_writer):
                self._writers.discard(writer)
                writer.close()
                with suppress(ConnectionError, OSError):
                    await writer.wait_closed()

    @staticmethod
    async def _pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Kopiert Bytes bis EOF von ``reader`` nach ``writer``."""
        try:
            while chunk := await reader.read(_BUFFER_SIZE):
                writer.write(chunk)
                await writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            writer.close()
            with suppress(ConnectionError, OSError):
                await writer.wait_closed()
