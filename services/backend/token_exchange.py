#!/usr/bin/env python3
# Linting: ruff check services/backend/token_exchange.py
# Testing: pytest tests/unit/test_backend_calc_auth.py
# Frameworks: ruff, pytest
"""RFC-8693-Token-Tausch des Backends gegen ein verengtes calcops-Token.

Der Worker tauscht das geprüfte Subjekt-Token des Aufrufers gegen ein
Access-Token mit Ziel ``calcops`` und Scope ``invoke``. Fehler werden als
``TokenExchangeError`` gemeldet, dessen Text weder Subjekt- noch Ziel-Token
enthält.
"""

from __future__ import annotations

from typing import Protocol, cast

import httpx

from services.backend.config import BackendSettings

_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:token-exchange"
_SUBJECT_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
_DEFAULT_AUDIENCE = "calcops"
_DEFAULT_SCOPE = "invoke"
_SUCCESS_STATUS = 200


class TokenExchangeError(RuntimeError):
    """Signalisiert einen fehlgeschlagenen Token-Tausch ohne Secret-Leak."""


class TokenExchangerProtocol(Protocol):
    """Schnittstelle zum Tauschen eines Subjekt-Tokens gegen ein Ziel-Token."""

    async def exchange(
        self,
        subject_token: str,
        audience: str = _DEFAULT_AUDIENCE,
        scope: str = _DEFAULT_SCOPE,
    ) -> str:
        """Tauscht das Subjekt-Token und liefert das Access-Token."""
        ...


class TokenExchangeClient:
    """Ruft den RFC-8693-Endpunkt des Frontend-BFF auf."""

    def __init__(
        self,
        token_url: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        """Speichert Endpunkt-URL und optionalen HTTP-Client.

        Args:
            token_url: Vollständige URL des Token-Exchange-Endpunkts.
            client: Optionaler wiederverwendbarer ``httpx.AsyncClient``; ohne
                Angabe wird pro Tausch ein eigener Client geöffnet.
        """
        self._token_url = token_url
        self._client = client

    @classmethod
    def from_settings(
        cls,
        settings: BackendSettings,
        client: httpx.AsyncClient | None = None,
    ) -> TokenExchangeClient:
        """Erzeugt einen Client mit Exchange-URL aus dem Auth-Issuer.

        Args:
            settings: Backend-Konfiguration mit ``auth_issuer``.
            client: Optionaler wiederverwendbarer ``httpx.AsyncClient``.

        Returns:
            Ein ``TokenExchangeClient`` für ``{auth_issuer}/auth/token-exchange``.
        """
        return cls(f"{settings.auth_issuer}/auth/token-exchange", client=client)

    async def exchange(
        self,
        subject_token: str,
        audience: str = _DEFAULT_AUDIENCE,
        scope: str = _DEFAULT_SCOPE,
    ) -> str:
        """Tauscht ein Subjekt-Token gegen ein calcops-Access-Token.

        Args:
            subject_token: Geprüftes Access-Token des Aufrufers.
            audience: Zielgruppe des neuen Tokens.
            scope: Angeforderter Scope des neuen Tokens.

        Returns:
            Der ``access_token`` aus der erfolgreichen Antwort.

        Raises:
            TokenExchangeError: Bei Transportfehler, Nicht-200-Antwort oder
                fehlendem Access-Token. Der Text enthält keine Tokens.
        """
        form = {
            "grant_type": _GRANT_TYPE,
            "subject_token": subject_token,
            "subject_token_type": _SUBJECT_TOKEN_TYPE,
            "audience": audience,
            "scope": scope,
        }
        try:
            response = await self._post(form)
        except httpx.HTTPError as exc:
            raise TokenExchangeError("Token-Tausch fehlgeschlagen: Transportfehler.") from exc
        if response.status_code != _SUCCESS_STATUS:
            raise TokenExchangeError(f"Token-Tausch abgelehnt (HTTP {response.status_code}).")
        try:
            payload = response.json()
        except ValueError as exc:
            raise TokenExchangeError("Token-Tausch lieferte keine gültige Antwort.") from exc
        if not isinstance(payload, dict):
            raise TokenExchangeError("Token-Tausch lieferte keine gültige Antwort.")
        fields = cast("dict[str, object]", payload)
        access_token = fields.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise TokenExchangeError("Token-Tausch lieferte kein Access-Token.")
        return access_token

    async def _post(self, form: dict[str, str]) -> httpx.Response:
        """Sendet das Formular an den Exchange-Endpunkt.

        Args:
            form: RFC-8693-Formularfelder.

        Returns:
            Die HTTP-Antwort des Endpunkts.

        Raises:
            httpx.HTTPError: Bei einem Transportfehler.
        """
        if self._client is not None:
            return await self._client.post(
                self._token_url,
                data=form,
                headers={"Accept": "application/json"},
            )
        async with httpx.AsyncClient() as client:
            return await client.post(
                self._token_url,
                data=form,
                headers={"Accept": "application/json"},
            )
