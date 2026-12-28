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

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class AdminUserUpdateRequest(BaseModel):
    """Teilweises Update eines Nutzers; mindestens ein Feld muss gesetzt sein."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["admin", "user"] | None = None
    disabled: bool | None = None
    password: str | None = None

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
