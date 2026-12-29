#!/usr/bin/env python3
# Linting: ruff check services/frontend/schemas.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, pydantic

"""Pydantic-Schemas der Browser-API des Frontend-BFF.

Alle Modelle lehnen unbekannte Felder ab (``extra="forbid"``) und bilden die
Ein- und Ausgaben der Login- und Admin-Endpunkte ab.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    """Anmelde-Body: Benutzername und Passwort."""

    model_config = ConfigDict(extra="forbid")

    username: Annotated[str, Field(min_length=1)]
    password: str = Field(min_length=1)


class AdminUserCreateRequest(BaseModel):
    """Body zum Anlegen eines Nutzers durch einen Admin."""

    model_config = ConfigDict(extra="forbid")

    username: Annotated[str, Field(min_length=1)]
    password: str = Field(min_length=1)
    role: Literal["admin", "user"]

    @field_validator("username")
    @classmethod
    def _pruefe_username(cls, wert: str) -> str:
        """Lehnt einen nur aus Leerraum bestehenden Benutzernamen ab."""
        if not wert.strip():
            raise ValueError("Der Benutzername darf nicht leer sein.")
        return wert


class AdminUserUpdateRequest(BaseModel):
    """Teilweises Update eines Nutzers; mindestens ein Feld muss gesetzt sein."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "user"] | None = None
    disabled: bool | None = None
    password: str | None = None

    @field_validator("password")
    @classmethod
    def _pruefe_passwort(cls, wert: str | None) -> str | None:
        """Lehnt ein leeres oder nur aus Leerraum bestehendes Passwort ab."""
        if wert is not None and not wert.strip():
            raise ValueError("Das Passwort darf nicht leer sein.")
        return wert

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> AdminUserUpdateRequest:
        """Lehnt ein vollständig leeres Update ab."""
        if self.role is None and self.disabled is None and self.password is None:
            raise ValueError("Mindestens ein Feld muss gesetzt sein.")
        return self


class AdminUserResponse(BaseModel):
    """Öffentliche Nutzerdaten; ohne Passwort-Hash."""

    model_config = ConfigDict(extra="forbid")

    id: int
    username: str
    role: str
    disabled: bool


class AdminUserListResponse(BaseModel):
    """Liste öffentlicher Nutzerdaten."""

    model_config = ConfigDict(extra="forbid")

    items: list[AdminUserResponse]


class CalculateRequest(BaseModel):
    """Body von ``POST /api/calculate``: zwei Operanden und ein Operator.

    Alle Felder sind Strings; die fachliche Validierung (Operandenformat,
    erlaubte Operatoren, Division durch null) übernimmt das Backend und wird
    dort als ``INVALID_ARGUMENT`` auf ``HTTP 422`` abgebildet.
    """

    model_config = ConfigDict(extra="forbid")

    operand_a: str
    operator: str
    operand_b: str


class Record(BaseModel):
    """Ein einzelner Berechnungseintrag der Historie beziehungsweise des Einzelabrufs.

    ``created_at`` ist der UTC-Zeitstempel im ISO-8601-Format mit ``Z``-Suffix.
    """

    model_config = ConfigDict(extra="forbid")

    calculation_id: str
    operand_a: str
    operator: str
    operand_b: str
    result: str
    created_at: str


class CalculationResponse(Record):
    """Antwort von ``POST /api/calculate`` (identisch zum ``Record``)."""


class HistoryResponse(BaseModel):
    """Antwort von ``GET /api/history``."""

    model_config = ConfigDict(extra="forbid")

    items: list[Record]
