#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/seed.py
# Testing: pytest tests/unit/test_auth_seed.py
# Frameworks: ruff, pytest
"""Idempotentes Anlegen der Startnutzer aus der Konfiguration.

Der Seed läuft einmal beim Start des Frontend-Service. Für jedes konfigurierte
Konto wird das Passwort gehasht und über das Nutzer-Repository angelegt; ein
bereits vorhandener Name bleibt unverändert. Klartext-Passwörter, Hashes und
Tokens gelangen nie in ein Log.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from services.frontend.auth.passwords import hash_password
from services.frontend.auth.users import UserCreatorProtocol
from services.shared.migrations import MigrationConnection, ensure_schema

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SeedAccount:
    """Ein beim Start anzulegendes Konto mit Klartext-Passwort.

    Das Passwort stammt aus der Umgebung und wird nur zum Hashen verwendet.
    """

    username: str
    password: str
    role: str


async def seed_users(
    repository: UserCreatorProtocol,
    accounts: Sequence[SeedAccount],
    logger: logging.Logger | None = None,
) -> list[str]:
    """Legt fehlende Konten an und liefert die Namen der neuen Nutzer.

    Vorhandene Namen werden übersprungen, damit ein Neustart weder Hashes noch
    Rollen überschreibt. Ein Fehler bei einem einzelnen Konto wird geloggt und
    beendet den Lauf nicht; die übrigen Konten werden weiter versucht.

    Args:
        repository: Nutzer-Repository mit idempotentem ``create``.
        accounts: Konfigurierte Konten in deterministischer Reihenfolge.
        logger: Optionaler Logger; ohne Angabe der Modul-Logger.

    Returns:
        Namen der tatsächlich neu angelegten Konten in Eingabereihenfolge.
    """
    log = logger if logger is not None else _LOGGER
    if not accounts:
        log.info("Keine Startnutzer konfiguriert; es wird nichts angelegt.")
        return []

    created: list[str] = []
    for account in accounts:
        try:
            record = await repository.create(
                account.username,
                hash_password(account.password),
                account.role,
            )
        except Exception:
            # Der Traceback enthält das Passwort nicht; der Name genügt zur
            # Zuordnung des fehlgeschlagenen Kontos.
            log.exception("Startnutzer konnte nicht angelegt werden: %s", account.username)
            continue
        if record is None:
            log.info("Startnutzer existiert bereits: %s", account.username)
        else:
            created.append(record.username)
            log.info("Startnutzer angelegt: %s", record.username)
    return created


async def ensure_schema_and_seed(
    migration_connection: MigrationConnection,
    repository: UserCreatorProtocol,
    accounts: Sequence[SeedAccount],
    logger: logging.Logger | None = None,
) -> list[str]:
    """Bringt zuerst das Schema auf Stand und legt danach fehlende Konten an.

    Damit läuft der Seed nie gegen eine noch fehlende ``users``-Tabelle. Ein
    Fehler der Migration propagiert: ohne gültiges Schema wird nichts angelegt.
    Fehler einzelner Konten behandelt :func:`seed_users` tolerant.

    Args:
        migration_connection: Verbindung für die idempotenten SQL-Migrationen.
        repository: Nutzer-Repository mit idempotentem ``create``.
        accounts: Konfigurierte Konten in deterministischer Reihenfolge.
        logger: Optionaler Logger; ohne Angabe der Modul-Logger.

    Returns:
        Namen der tatsächlich neu angelegten Konten in Eingabereihenfolge.
    """
    await ensure_schema(migration_connection)
    return await seed_users(repository, accounts, logger)
