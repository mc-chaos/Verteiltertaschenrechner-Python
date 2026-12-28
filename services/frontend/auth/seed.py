#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth/seed.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, asyncpg

"""Seed der Startnutzer und Schema-Vorbereitung des Frontend-BFF.

Beim Start legt das Frontend fehlende Startkonten (``admin``, ``user1``,
``user2``) idempotent an und wendet zuvor die Schema-Migrationen an. Vorhandene
Konten bleiben unverändert; Passwörter oder Hashes erscheinen nie in Logs.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from services.frontend.auth.passwords import hash_password
from services.frontend.auth.users import AdminUserRepositoryProtocol
from services.frontend.config import SeedAccount
from services.shared.migrations import MigrationConnection, apply_migrations


async def seed_users(
    repository: AdminUserRepositoryProtocol,
    accounts: Sequence[SeedAccount],
    logger: logging.Logger | None = None,
) -> list[str]:
    """Legt fehlende Startkonten an und liefert die neu angelegten Namen.

    Vorhandene Konten bleiben unverändert; Logmeldungen enthalten keine
    Passwörter oder Hashes.

    Args:
        repository: Das Admin-Repository für ``create``.
        accounts: Die zu seedenden Konten.
        logger: Optionaler Logger; ohne Angabe bleibt der Seed stumm.

    Returns:
        Die Liste der neu angelegten Benutzernamen.

    Beispiel:
        >>> await seed_users(repository, accounts)
        ['admin', 'user1', 'user2']
    """
    angelegt: list[str] = []
    for account in accounts:
        try:
            hashed = hash_password(account.password)
            record = await repository.create(account.username, hashed, account.role)
        except Exception as exc:
            if logger is not None:
                logger.info(
                    "Startnutzer %s konnte nicht angelegt werden: %s", account.username, exc
                )
            continue
        if record is not None:
            angelegt.append(account.username)
    return angelegt


async def ensure_schema_and_seed(
    connection: MigrationConnection,
    repository: AdminUserRepositoryProtocol,
    accounts: Sequence[SeedAccount],
    logger: logging.Logger | None = None,
) -> list[str]:
    """Wendet die Migrationen an und seedet anschließend die Startkonten.

    Migrationsfehler propagieren; Seed-Fehler blockieren den Start nicht.

    Args:
        connection: Die Verbindung für ``apply_migrations``.
        repository: Das Admin-Repository für den Seed.
        accounts: Die zu seedenden Konten.
        logger: Optionaler Logger.

    Returns:
        Die neu angelegten Benutzernamen des Seeds.

    Beispiel:
        >>> await ensure_schema_and_seed(connection, repository, accounts)
        ['admin', 'user1', 'user2']
    """
    await apply_migrations(connection)
    return await seed_users(repository, accounts, logger)
