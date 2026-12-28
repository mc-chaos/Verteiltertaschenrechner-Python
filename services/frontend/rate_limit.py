#!/usr/bin/env python3
# Linting: ruff check services/frontend/rate_limit.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Fensterbasiertes Rate-Limiting für Login und OTLP-Token-Minting.

Der ``WindowRateLimiter`` zählt Versuche je Schlüssel innerhalb eines festen
Zeitfensters; ``LoginRateLimiter`` (5/60 s) und ``MintRateLimiter`` (30/60 s)
pinnen die Grenzen der Spezifikation.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from typing import Final

_LOGIN_MAX_ATTEMPTS: Final[int] = 5
_MINT_MAX_ATTEMPTS: Final[int] = 30
_WINDOW_SECONDS: Final[float] = 60.0


class WindowRateLimiter:
    """Zählt Versuche je Schlüssel in einem festen Zeitfenster."""

    def __init__(
        self,
        max_attempts: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialisiert den Limiter mit Grenze, Fenster und Zeitquelle.

        Args:
            max_attempts: Die Zahl erlaubter Versuche je Fenster.
            window_seconds: Die Fensterlänge in Sekunden.
            clock: Optionale monotone Zeitquelle.
        """
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._clock = clock
        self._versuche: dict[str, list[float]] = {}

    def allow(self, key: str) -> int | None:
        """Erlaubt oder verweigert einen Versuch für ``key``.

        Args:
            key: Der Begrenzungsschlüssel (z. B. normalisierter Benutzername).

        Returns:
            ``None`` bei Erlaubnis, sonst die Retry-After-Sekunden (mindestens
            ``1``).
        """
        jetzt = self._clock()
        fenster_beginn = jetzt - self._window_seconds
        zeiten = [t for t in self._versuche.get(key, []) if t > fenster_beginn]
        if len(zeiten) >= self._max_attempts:
            rest = zeiten[0] + self._window_seconds - jetzt
            self._versuche[key] = zeiten
            return max(1, math.ceil(rest))
        zeiten.append(jetzt)
        self._versuche[key] = zeiten
        return None

    def reset(self, key: str) -> None:
        """Setzt den Zähler für ``key`` zurück.

        Args:
            key: Der Begrenzungsschlüssel.
        """
        self._versuche.pop(key, None)


class LoginRateLimiter(WindowRateLimiter):
    """Rate-Limiter für Anmeldeversuche: 5 Versuche je 60 Sekunden."""

    def __init__(self) -> None:
        """Pinnt die Login-Grenzen der Spezifikation."""
        super().__init__(max_attempts=_LOGIN_MAX_ATTEMPTS, window_seconds=_WINDOW_SECONDS)


class MintRateLimiter(WindowRateLimiter):
    """Rate-Limiter für das OTLP-Token-Minting: 30 Versuche je 60 Sekunden."""

    def __init__(self) -> None:
        """Pinnt die Minting-Grenzen der Spezifikation."""
        super().__init__(max_attempts=_MINT_MAX_ATTEMPTS, window_seconds=_WINDOW_SECONDS)
