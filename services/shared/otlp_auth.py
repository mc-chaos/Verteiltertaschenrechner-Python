#!/usr/bin/env python3
# Linting: ruff check services/shared/otlp_auth.py
# Testing: pytest tests/unit/test_otlp_workload_auth.py
# Frameworks: ruff, pytest
"""Workload-Token-Authentifizierung für den OTLP/gRPC-Export.

Der Collector verlangt bei abgesicherten OTLP-Endpunkten ein Bearer-Token aus
einem OAuth2-Client-Credentials-Grant. Dieses Modul beschafft das Token,
cached es bis kurz vor Ablauf und hängt es als gRPC-Metadaten an jeden RPC.
Fetcher und Uhr sind injizierbar, damit Tests ohne Netzwerk auskommen.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import cast

import grpc

__all__ = [
    "WorkloadTokenError",
    "WorkloadTokenMetadataPlugin",
    "WorkloadTokenProvider",
    "build_grpc_credentials",
    "credentials_from_env",
]

_HTTP_TIMEOUT_SECONDS = 10.0
# Reihenfolge: Token-Endpunkt, Client-ID, Client-Secret, CA-Cert-Datei.
_OTLP_AUTH_ENV_VARS = ("OTLP_TOKEN_URL", "OTLP_CLIENT_ID", "OTLP_CLIENT_SECRET")
_OTLP_CA_CERT_FILE_VAR = "OTLP_CA_CERT_FILE"
_BEARER_PREFIX = "Bearer "
_REDACTION = "***"

TokenFetcher = Callable[..., tuple[str, float]]
"""Injizierbarer Fetcher: liefert Access-Token und Gültigkeitsdauer in Sekunden."""

Clock = Callable[[], float]
"""Injizierbare Uhr: liefert den aktuellen Zeitpunkt in Sekunden."""


class WorkloadTokenError(RuntimeError):
    """Fehler beim Abruf eines Workload-Tokens.

    Der Text enthält weder das Client-Geheimnis noch ein Access-Token.
    """


def _redact(message: str, secrets: Sequence[str]) -> str:
    """Entfernt Geheimnisse aus einem Fehlertext.

    Args:
        message: Ursprünglicher Fehlertext, ggf. mit Geheimnissen.
        secrets: Werte, die im Text durch ``***`` ersetzt werden.

    Returns:
        Der bereinigte Fehlertext.
    """
    redacted = message
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, _REDACTION)
    return redacted


def _default_fetch(token_url: str, client_id: str, client_secret: str) -> tuple[str, float]:
    """Holt ein Access-Token per OAuth2-Client-Credentials-Grant.

    Der Grant wird form-encoded per ``urllib.request`` an den Token-Endpunkt
    gesendet.

    Args:
        token_url: Token-Endpunkt des Autorisierungsservers.
        client_id: Öffentliche Client-ID der Workload.
        client_secret: Client-Geheimnis; wird nie protokolliert.

    Returns:
        Access-Token und dessen Gültigkeitsdauer in Sekunden.

    Raises:
        WorkloadTokenError: Wenn die Antwort kein gültiges Token enthält.
    """
    body = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        token_url,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=_HTTP_TIMEOUT_SECONDS) as response:
        raw_payload = response.read()
    payload = cast("dict[str, object]", json.loads(raw_payload))
    access_token = payload.get("access_token")
    expires_in = payload.get("expires_in")
    if not isinstance(access_token, str) or not access_token:
        raise WorkloadTokenError("Die Token-Antwort enthält kein access_token.")
    if isinstance(expires_in, bool) or not isinstance(expires_in, (int, float)):
        raise WorkloadTokenError("Die Token-Antwort enthält kein gültiges expires_in.")
    return access_token, float(expires_in)


class WorkloadTokenProvider:
    """Beschafft und cached Workload-Tokens für den OTLP/gRPC-Export.

    Das Token gilt bis kurz vor Ablauf (``refresh_skew_seconds``) als
    verwendbar. Abrufe sind durch eine Sperre serialisiert, damit parallele
    Exporte höchstens einen Fetch auslösen. Schlägt ein Abruf fehl, wird kein
    abgelaufenes Token weiterverwendet (fail closed).
    """

    def __init__(
        self,
        token_url: str,
        client_id: str,
        client_secret: str,
        *,
        clock: Clock = time.monotonic,
        fetch: TokenFetcher = _default_fetch,
        refresh_skew_seconds: float = 10.0,
    ) -> None:
        """Speichert Endpunkt, Client-Daten und die injizierbaren Abhängigkeiten.

        Args:
            token_url: Token-Endpunkt des Autorisierungsservers.
            client_id: Öffentliche Client-ID der Workload.
            client_secret: Client-Geheimnis; wird nie ausgegeben.
            clock: Uhr für Ablaufprüfungen in Sekunden.
            fetch: Fetcher, der ``(token, expires_in)`` liefert.
            refresh_skew_seconds: Puffer vor Ablauf, ab dem erneuert wird.
        """
        self._token_url = token_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._clock = clock
        self._fetch = fetch
        self._refresh_skew_seconds = refresh_skew_seconds
        self._lock = threading.Lock()
        self._token: str | None = None
        self._expires_at = 0.0

    def get_token(self) -> str:
        """Liefert ein gültiges Access-Token und erneuert es bei Bedarf.

        Returns:
            Ein noch nicht abgelaufenes Access-Token.

        Raises:
            WorkloadTokenError: Wenn kein Token beschafft werden kann; ein
                abgelaufenes Token wird nie zurückgegeben.
        """
        with self._lock:
            now = self._clock()
            if self._token is not None and now < self._expires_at - self._refresh_skew_seconds:
                return self._token
            return self._refresh_locked(now)

    def metadata(self) -> tuple[tuple[str, str], ...]:
        """Liefert den Authorization-Bearer-Header als gRPC-Metadaten.

        Returns:
            Genau ein Eintrag ``("authorization", "Bearer <token>")``.

        Raises:
            WorkloadTokenError: Wenn kein gültiges Token beschafft werden kann.
        """
        return (("authorization", f"{_BEARER_PREFIX}{self.get_token()}"),)

    def _refresh_locked(self, now: float) -> str:
        """Fetcht unter gehaltener Sperre ein neues Token.

        Args:
            now: Aktueller Zeitpunkt der injizierten Uhr.

        Returns:
            Das frisch bezogene Access-Token.

        Raises:
            WorkloadTokenError: Wenn der Abruf fehlschlägt; der Fehlertext ist
                um Client-Geheimnis und altes Token bereinigt.
        """
        stale_token = self._token
        try:
            token, expires_in = self._fetch(
                self._token_url,
                self._client_id,
                self._client_secret,
            )
        except Exception as error:
            self._token = None
            self._expires_at = 0.0
            secrets = [self._client_secret]
            if stale_token is not None:
                secrets.append(stale_token)
            message = _redact(f"Workload-Token-Abruf fehlgeschlagen: {error}", secrets)
            raise WorkloadTokenError(message) from error
        self._token = token
        self._expires_at = now + expires_in
        return token


class WorkloadTokenMetadataPlugin(grpc.AuthMetadataPlugin):
    """gRPC-AuthMetadataPlugin, das Workload-Tokens als Bearer-Header setzt."""

    def __init__(self, provider: WorkloadTokenProvider) -> None:
        """Speichert den Token-Provider.

        Args:
            provider: Quelle für gültige Workload-Tokens.
        """
        self._provider = provider

    def __call__(
        self,
        context: grpc.AuthMetadataContext,
        callback: grpc.AuthMetadataPluginCallback,
    ) -> None:
        """Übergibt Metadaten oder einen bereinigten Fehler an gRPC.

        Args:
            context: gRPC-Kontext des laufenden RPC; wird hier nicht benötigt.
            callback: Callback, der Metadaten oder Fehler entgegennimmt.
        """
        del context
        try:
            metadata = self._provider.metadata()
        except Exception as error:
            callback((), error)
        else:
            callback(metadata, None)


def build_grpc_credentials(
    provider: WorkloadTokenProvider, root_certificates: bytes | None = None
) -> grpc.ChannelCredentials:
    """Erzeugt gRPC-Channel-Credentials mit Workload-Token-Authentifizierung.

    Kombiniert TLS-Channel-Credentials (lokal oder mit CA-Zertifikat) mit den
    Metadaten-Credentials des Token-Plugins.

    Args:
        provider: Quelle für gültige Workload-Tokens.
        root_certificates: Optionale PEM-codierte CA-Zertifikate als Bytes.
            Wenn ``None``, werden lokale Channel-Credentials verwendet
            (für lokale Collector ohne TLS). Wenn gesetzt, werden
            ``ssl_channel_credentials`` mit den übergebenen Zertifikaten
            verwendet (für Remote-Collector mit TLS).

    Returns:
        Zusammengesetzte Channel-Credentials für den OTLP/gRPC-Export.
    """
    plugin = WorkloadTokenMetadataPlugin(provider)
    call_credentials = grpc.metadata_call_credentials(plugin)
    if root_certificates is None:
        channel_credentials = grpc.local_channel_credentials()
    else:
        channel_credentials = grpc.ssl_channel_credentials(root_certificates=root_certificates)
    return grpc.composite_channel_credentials(channel_credentials, call_credentials)


def credentials_from_env(
    environ: Mapping[str, str] | None = None,
) -> grpc.ChannelCredentials | None:
    """Erzeugt OTLP/gRPC-Credentials aus der Umgebungskonfiguration.

    Gelesen werden ``OTLP_TOKEN_URL``, ``OTLP_CLIENT_ID``,
    ``OTLP_CLIENT_SECRET`` und optional ``OTLP_CA_CERT_FILE``. Leere Strings
    gelten wie nicht gesetzte Variablen.

    Args:
        environ: Mapping mit Umgebungsvariablen; ohne Angabe wird
            ``os.environ`` verwendet.

    Returns:
        Channel-Credentials mit Workload-Token-Authentifizierung oder ``None``,
        wenn keine der Auth-Variablen gesetzt ist.

    Raises:
        ValueError: Wenn nur ein Teil der Auth-Variablen gesetzt ist oder die
            CA-Cert-Datei nicht existiert; die Meldung nennt ausschließlich die
            fehlenden Variablennamen bzw. den Dateipfad, nie Werte.
        OSError: Wenn die CA-Cert-Datei nicht gelesen werden kann.
    """
    source = os.environ if environ is None else environ
    token_url, client_id, client_secret = (source.get(name, "") for name in _OTLP_AUTH_ENV_VARS)
    if not (token_url or client_id or client_secret):
        return None
    missing = [
        name
        for name, value in zip(
            _OTLP_AUTH_ENV_VARS, (token_url, client_id, client_secret), strict=True
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "Unvollständige OTLP-Authentifizierungskonfiguration; fehlende Variablen: "
            + ", ".join(missing)
        )

    # CA-Cert-Datei verarbeiten (optional)
    root_certificates: bytes | None = None
    ca_cert_file = source.get(_OTLP_CA_CERT_FILE_VAR, "")
    if ca_cert_file:
        try:
            root_certificates = Path(ca_cert_file).read_bytes()
        except OSError as error:
            raise ValueError(
                f"CA-Cert-Datei konnte nicht gelesen werden: {ca_cert_file}"
            ) from error

    provider = WorkloadTokenProvider(token_url, client_id, client_secret)
    return build_grpc_credentials(provider, root_certificates=root_certificates)
