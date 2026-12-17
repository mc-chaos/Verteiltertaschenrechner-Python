#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_otlp_workload_auth.py
# Testing: pytest tests/unit/test_otlp_workload_auth.py
# Frameworks: ruff, pytest
"""Unit-Tests für Workload-Token-Authentifizierung am OTLP/gRPC-Export.

Das zu testende Modul ``services.shared.otlp_auth`` wird erst zur Laufzeit
importiert: Die Tests beschreiben die öffentliche Schnittstelle
(``WorkloadTokenProvider``, ``WorkloadTokenMetadataPlugin``,
``build_grpc_credentials``) und sind bewusst RED, bis sie implementiert ist.

Es gibt keinen echten Netzwerkzugriff: Fetcher und Uhr werden injiziert.
"""

from __future__ import annotations

import importlib
import threading
from collections.abc import Callable, Sequence
from typing import Any

import grpc

_TOKEN_URL = "https://issuer.example/token"
_CLIENT_ID = "calc-collector"
_CLIENT_CREDENTIAL = "s3cr3t-client-value"
_TOKEN_ONE = "access-token-one"
_TOKEN_TWO = "access-token-two"
_COLLECTOR_URL = "https://collector.example:4317"


def _auth_module() -> Any:
    """Importiert das noch zu implementierende OTLP-Auth-Modul zur Laufzeit."""
    return importlib.import_module("services.shared.otlp_auth")


class FakeClock:
    """Steuerbare Uhr in Sekunden für deterministische Ablauftests."""

    def __init__(self, now: float = 1000.0) -> None:
        """Startet die Uhr bei einem festen Zeitpunkt."""
        self.now = now

    def __call__(self) -> float:
        """Liefert die aktuelle Fake-Zeit."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Verschiebt die Uhr um die angegebenen Sekunden."""
        self.now += seconds


class FakeFetcher:
    """Injizierbarer Token-Fetcher mit Aufrufprotokoll und Fehlersteuerung.

    Jeder Aufruf liefert die nächste vorbereitete Antwort; ist die Liste
    erschöpft, wird die letzte Antwort wiederholt. Ist ``error`` gesetzt,
    wirft jeder Aufruf diesen Fehler.
    """

    def __init__(self, responses: Sequence[tuple[str, float]] | None = None) -> None:
        """Speichert die Antworten und initialisiert das Aufrufprotokoll."""
        self.responses: list[tuple[str, float]] = list(responses or [(_TOKEN_ONE, 60.0)])
        self.calls: list[tuple[tuple[str, ...], dict[str, str]]] = []
        self.error: Exception | None = None

    def __call__(self, *args: str, **kwargs: str) -> tuple[str, float]:
        """Zeichnet den Aufruf auf und liefert Antwort oder wirft den Fehler."""
        self.calls.append((args, kwargs))
        if self.error is not None:
            raise self.error
        index = min(len(self.calls) - 1, len(self.responses) - 1)
        return self.responses[index]


class BlockingFetcher:
    """Fetcher, der den ersten Aufruf blockiert, bis der Test ihn freigibt.

    Ein zweiter gleichzeitiger Aufruf setzt ``second_entered``; damit lässt
    sich eine fehlende Sperre im Provider erkennen.
    """

    def __init__(self) -> None:
        """Initialisiert Zähler, Sperre und Synchronisations-Events."""
        self.calls = 0
        self.entered = threading.Event()
        self.release = threading.Event()
        self.second_entered = threading.Event()
        self._lock = threading.Lock()

    def __call__(self, *args: str, **kwargs: str) -> tuple[str, float]:
        """Zählt den Aufruf, blockiert bis zur Freigabe und liefert ein Token."""
        del args, kwargs
        with self._lock:
            self.calls += 1
            call_number = self.calls
        if call_number > 1:
            self.second_entered.set()
        self.entered.set()
        self.release.wait(timeout=5.0)
        return (_TOKEN_ONE, 60.0)


class FakeAuthMetadataContext:
    """Minimaler Ersatz für den gRPC-Metadata-Kontext."""

    service_url = _COLLECTOR_URL


class CallbackRecorder:
    """Zeichnet Metadaten und Fehler des gRPC-Metadata-Callbacks auf."""

    def __init__(self) -> None:
        """Initialisiert einen leeren Callback-Zustand."""
        self.metadata: tuple[tuple[str, str], ...] | None = None
        self.error: Exception | None = None

    def __call__(
        self,
        metadata: tuple[tuple[str, str], ...] | None,
        error: Exception | None,
    ) -> None:
        """Speichert die vom Plugin übergebenen Metadaten und den Fehler."""
        self.metadata = metadata
        self.error = error


def _provider(
    *,
    clock: Callable[[], float],
    fetch: Callable[..., tuple[str, float]],
    refresh_skew_seconds: float = 10.0,
) -> Any:
    """Erzeugt einen Provider mit injizierter Uhr und injiziertem Fetcher."""
    return _auth_module().WorkloadTokenProvider(
        _TOKEN_URL,
        _CLIENT_ID,
        _CLIENT_CREDENTIAL,
        clock=clock,
        fetch=fetch,
        refresh_skew_seconds=refresh_skew_seconds,
    )


def _get_token_error(provider: Any) -> Exception:
    """Ruft ``get_token`` auf und liefert den erwarteten Fehler."""
    try:
        provider.get_token()
    except Exception as error:
        return error
    raise AssertionError("get_token hätte einen Fehler werfen müssen")


# ---------------------------------------------------------------------------
# Caching und Erneuerung
# ---------------------------------------------------------------------------


def test_get_token_caches_until_expiry() -> None:
    """Zwei Aufrufe innerhalb der Gültigkeit lösen nur einen Fetch aus."""
    fetcher = FakeFetcher([(_TOKEN_ONE, 60.0)])
    provider = _provider(clock=FakeClock(), fetch=fetcher)

    assert provider.get_token() == _TOKEN_ONE
    assert provider.get_token() == _TOKEN_ONE

    assert len(fetcher.calls) == 1


def test_get_token_refreshes_once_inside_skew_window() -> None:
    """Erst im Puffer vor dem Ablauf (``exp - skew <= now``) wird neu gefetcht."""
    clock = FakeClock(1000.0)
    fetcher = FakeFetcher([(_TOKEN_ONE, 60.0), (_TOKEN_TWO, 60.0)])
    provider = _provider(clock=clock, fetch=fetcher, refresh_skew_seconds=10.0)

    assert provider.get_token() == _TOKEN_ONE

    clock.advance(49.0)
    assert provider.get_token() == _TOKEN_ONE
    assert len(fetcher.calls) == 1

    clock.advance(2.0)
    assert provider.get_token() == _TOKEN_TWO
    assert len(fetcher.calls) == 2


def test_expired_token_with_failing_fetch_raises_instead_of_reusing() -> None:
    """Nach Ablauf und Fetch-Fehler wird ein Fehler geworfen, kein altes Token."""
    clock = FakeClock(1000.0)
    fetcher = FakeFetcher([(_TOKEN_ONE, 20.0)])
    provider = _provider(clock=clock, fetch=fetcher, refresh_skew_seconds=10.0)
    assert provider.get_token() == _TOKEN_ONE

    clock.advance(21.0)
    fetcher.error = RuntimeError("Token-Endpunkt nicht erreichbar")

    error = _get_token_error(provider)

    assert _TOKEN_ONE not in str(error)


# ---------------------------------------------------------------------------
# Metadaten und gRPC-Plugin
# ---------------------------------------------------------------------------


def test_metadata_returns_exact_bearer_header() -> None:
    """``metadata`` liefert genau den Authorization-Bearer-Header."""
    provider = _provider(clock=FakeClock(), fetch=FakeFetcher([(_TOKEN_ONE, 60.0)]))

    assert provider.metadata() == (("authorization", f"Bearer {_TOKEN_ONE}"),)


def test_metadata_plugin_injects_header_without_error() -> None:
    """Das Plugin schreibt den Bearer-Header und meldet keinen Fehler."""
    provider = _provider(clock=FakeClock(), fetch=FakeFetcher([(_TOKEN_ONE, 60.0)]))
    plugin = _auth_module().WorkloadTokenMetadataPlugin(provider)
    callback = CallbackRecorder()

    plugin(FakeAuthMetadataContext(), callback)

    assert callback.error is None
    assert callback.metadata == (("authorization", f"Bearer {_TOKEN_ONE}"),)


def test_metadata_plugin_reports_provider_error() -> None:
    """Wirft der Provider, erhält der Callback den Fehler und keine Metadaten."""
    fetcher = FakeFetcher()
    fetcher.error = RuntimeError("Token-Endpunkt nicht erreichbar")
    provider = _provider(clock=FakeClock(), fetch=fetcher)
    plugin = _auth_module().WorkloadTokenMetadataPlugin(provider)
    callback = CallbackRecorder()

    plugin(FakeAuthMetadataContext(), callback)

    assert callback.error is not None
    assert not callback.metadata


def test_build_grpc_credentials_returns_channel_credentials() -> None:
    """Die gebauten Credentials sind echte gRPC-Channel-Credentials."""
    provider = _provider(clock=FakeClock(), fetch=FakeFetcher([(_TOKEN_ONE, 60.0)]))

    credentials = _auth_module().build_grpc_credentials(provider)

    assert isinstance(credentials, grpc.ChannelCredentials)


# ---------------------------------------------------------------------------
# Geheimhaltung
# ---------------------------------------------------------------------------


def test_error_message_never_contains_secret_or_token() -> None:
    """Fehlertexte geben weder ``client_secret`` noch ein Token preis."""
    clock = FakeClock(1000.0)
    fetcher = FakeFetcher([(_TOKEN_ONE, 20.0)])
    provider = _provider(clock=clock, fetch=fetcher, refresh_skew_seconds=10.0)
    assert provider.get_token() == _TOKEN_ONE

    clock.advance(21.0)
    fetcher.error = RuntimeError(f"{_TOKEN_ONE} rejected for {_CLIENT_CREDENTIAL}")

    error = _get_token_error(provider)

    assert _CLIENT_CREDENTIAL not in str(error)
    assert _TOKEN_ONE not in str(error)


# ---------------------------------------------------------------------------
# Nebenläufigkeit
# ---------------------------------------------------------------------------


def test_concurrent_get_token_fetches_at_most_once() -> None:
    """Zwei parallele Aufrufe lösen dank Sperre höchstens einen Fetch aus.

    Der zweite Thread darf den Fetcher nicht betreten, solange der erste
    blockiert. Die Wartezeit ist nur eine Obergrenze für die Erkennung einer
    fehlenden Sperre; bei korrekter Sperre läuft sie ab und der Test besteht.
    """
    fetcher = BlockingFetcher()
    provider = _provider(clock=FakeClock(), fetch=fetcher)
    results: list[str] = []

    def worker() -> None:
        results.append(provider.get_token())

    first = threading.Thread(target=worker)
    second = threading.Thread(target=worker)

    first.start()
    assert fetcher.entered.wait(timeout=5.0)
    second.start()
    assert not fetcher.second_entered.wait(timeout=1.0)
    fetcher.release.set()
    first.join(timeout=5.0)
    second.join(timeout=5.0)

    assert fetcher.calls == 1
    assert results == [_TOKEN_ONE, _TOKEN_ONE]
