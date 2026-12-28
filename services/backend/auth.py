#!/usr/bin/env python3
# Linting: ruff check services/backend/auth.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Authentifizierung und Autorisierung des Backends.

Bis TASK-59 (JWKS-Prüfung) steht nur ein Fail-Closed-Validator bereit, der
jede Anfrage ablehnt. Das Modul definiert den Validierungsvertrag sowie die
Identitäts- und Fehlertypen, auf die der gRPC-Servicer abbildet.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TokenIdentity:
    """Die aus einem Bearer-Token abgeleitete Identität des Aufrufers.

    Attributes:
        subject: Die stabile Subjektkennung (``sub``) des Tokens.
        name: Der Anzeigename des Aufrufers.
        role: Die Rolle des Aufrufers; erlaubt sind ``admin`` und ``user``.

    Beispiel:
        >>> TokenIdentity(subject="u1", name="Alice")
        TokenIdentity(subject='u1', name='Alice', role='user')
    """

    subject: str
    name: str
    role: str = "user"


class InvalidTokenError(Exception):
    """Signalisiert ein fehlendes, abgelaufenes oder ungültiges Token."""


class PermissionDeniedError(Exception):
    """Signalisiert eine unzureichende Rolle des Aufrufers."""


class AuthValidatorProtocol(Protocol):
    """Vertrag für die Validierung des ``authorization``-Headers."""

    async def validate(
        self, authorization: str | None, *, audience: str = "backend"
    ) -> TokenIdentity:
        """Validiert ein Bearer-Token und liefert die zugehörige Identität.

        Args:
            authorization: Der Wert des ``authorization``-Metadata-Eintrags
                oder ``None``, wenn er fehlt.
            audience: Die erwartete Audience des Tokens.

        Returns:
            Die geprüfte ``TokenIdentity``.

        Raises:
            InvalidTokenError: Wenn das Token fehlt oder ungültig ist.
            PermissionDeniedError: Wenn die Rolle nicht zugelassen ist.
        """
        ...


class FailClosedAuthValidator:
    """Fail-Closed-Platzhalter der Authentifizierung bis TASK-59 (JWKS).

    Der Validator ist absichtlich fail-closed: Jede Anfrage wird abgelehnt,
    bis die JWKS-Prüfung (TASK-59) die Validierung übernimmt. Der Aufruf von
    ``validate`` wirft daher immer einen ``InvalidTokenError`` mit der
    deutschen Meldung ``Der Authentifizierungs-Validator ist nicht
    konfiguriert.``.

    Beispiel:
        >>> validator = FailClosedAuthValidator()
    """

    async def validate(
        self, authorization: str | None, *, audience: str = "backend"
    ) -> TokenIdentity:
        """Lehnt jede Anfrage ab, bis der JWKS-Validator (TASK-59) folgt.

        Args:
            authorization: Der Wert des ``authorization``-Metadata-Eintrags
                oder ``None``, wenn er fehlt.
            audience: Die erwartete Audience des Tokens.

        Returns:
            Niemals; die Methode wirft immer.

        Raises:
            InvalidTokenError: Immer, mit der Meldung
                ``Der Authentifizierungs-Validator ist nicht konfiguriert.``.
        """
        raise InvalidTokenError("Der Authentifizierungs-Validator ist nicht konfiguriert.")
