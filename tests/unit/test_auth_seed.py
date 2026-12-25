#!/usr/bin/env python3
# Linting: ruff check tests/unit/test_auth_seed.py
# Testing: pytest tests/unit/test_auth_seed.py
# Frameworks: ruff, pytest
"""Unit-Tests für den idempotenten Startnutzer-Seed.

Das Fake-Repository hält die Nutzer im Speicher und zeichnet ``create``-Aufrufe
auf; ein echter Datenbankzugriff findet nicht statt. Die Tests prüfen den
Vertrag: nur konfigurierte Konten, keine Überschreibung, Idempotenz und keine
Secrets in Logs.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from functools import cache
from types import TracebackType
from typing import Any

import pytest

from services.frontend.auth.passwords import hash_password, verify_password
from services.frontend.auth.users import UserRecord
from services.shared.migrations import MigrationConnection


def _seed() -> Any:
    """Importiert das Seed-Modul zur Laufzeit; es existiert noch nicht (RED)."""
    from services.frontend.auth import seed

    return seed


@cache
def _hash_once(password: str) -> str:
    """Hasht ein Testpasswort nur einmal; Argon2 ist absichtlich teuer."""
    return hash_password(password)


@pytest.fixture(autouse=True)
def _cached_seed_hashes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lässt den Seed pro Passwort einmal hashen; die Hashes bleiben echt und prüfbar."""
    monkeypatch.setattr(_seed(), "hash_password", _hash_once)


class FakeUserRepository:
    """In-Memory-Ersatz für ``UserRepository`` mit aufgezeichneten Aufrufen."""

    def __init__(
        self,
        existing: Sequence[UserRecord] | None = None,
        *,
        events: list[str] | None = None,
        raise_for: Sequence[str] = (),
    ) -> None:
        """Indiziert vorhandene Nutzer nach Name und merkt sich Fehlerfälle."""
        self.by_name: dict[str, UserRecord] = {record.username: record for record in existing or []}
        self.create_calls: list[tuple[str, str, str]] = []
        self.events = events if events is not None else []
        self.raise_for = set(raise_for)

    async def create(
        self,
        username: str,
        password_hash: str,
        role: str,
    ) -> UserRecord | None:
        """Legt neue Nutzer an und liefert bei Namenskonflikt ``None``."""
        self.create_calls.append((username, password_hash, role))
        self.events.append(f"create:{username}")
        if username in self.raise_for:
            raise RuntimeError(f"Konto {username} konnte nicht angelegt werden")
        if username in self.by_name:
            return None
        record = UserRecord(
            user_id=len(self.by_name) + 1,
            username=username,
            role=role,
            password_hash=password_hash,
            disabled=False,
        )
        self.by_name[username] = record
        return record

    async def get_by_username(self, username: str) -> UserRecord | None:
        """Liefert den Nutzer zum Namen (für die Protokoll-Konformität)."""
        return self.by_name.get(username)

    async def get_by_id(self, user_id: int) -> UserRecord | None:
        """Liefert den Nutzer zur ID (für die Protokoll-Konformität)."""
        return next(
            (record for record in self.by_name.values() if record.user_id == user_id),
            None,
        )


class _RecordingTransaction:
    """Transaktions-Kontextmanager, der nur Öffnen und Schließen aufzeichnet."""

    def __init__(self, events: list[str]) -> None:
        self._events = events

    async def __aenter__(self) -> object:
        self._events.append("begin")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool:
        self._events.append("commit")
        return False


class RecordingMigrationConnection:
    """Fake-Verbindung: zeichnet Migrationsbefehle auf und kann gezielt scheitern."""

    def __init__(self, events: list[str] | None = None, *, fail: bool = False) -> None:
        self.events = events if events is not None else []
        self.fail = fail

    async def execute(self, query: str, *args: object) -> object:
        self.events.append("execute")
        if self.fail:
            raise RuntimeError("Migration fehlgeschlagen")
        return "OK"

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        self.events.append("fetch")
        return []

    def transaction(self) -> AbstractAsyncContextManager[object]:
        return _RecordingTransaction(self.events)


async def test_seed_users_creates_configured_accounts_with_hashed_passwords() -> None:
    """Ein erstes Seeding legt die Konten mit Hash und korrekter Rolle an."""
    seed = _seed()
    repository = FakeUserRepository()
    accounts = [
        seed.SeedAccount(username="admin", password="admin-geheim", role="admin"),
        seed.SeedAccount(username="user1", password="user1-geheim", role="user"),
    ]

    created = await seed.seed_users(repository, accounts)

    assert created == ["admin", "user1"]
    assert [call[0] for call in repository.create_calls] == ["admin", "user1"]
    assert [call[2] for call in repository.create_calls] == ["admin", "user"]

    admin = repository.by_name["admin"]
    user1 = repository.by_name["user1"]
    assert admin.password_hash != "admin-geheim"
    assert user1.password_hash != "user1-geheim"
    assert verify_password("admin-geheim", admin.password_hash) is True
    assert verify_password("user1-geheim", user1.password_hash) is True


async def test_seed_users_second_run_creates_nothing() -> None:
    """Ein zweiter Lauf ist idempotent: keine neuen Konten, unveränderte Hashes."""
    seed = _seed()
    repository = FakeUserRepository()
    accounts = [seed.SeedAccount(username="admin", password="admin-geheim", role="admin")]

    first = await seed.seed_users(repository, accounts)
    hashes_after_first = {name: record.password_hash for name, record in repository.by_name.items()}
    second = await seed.seed_users(repository, accounts)

    assert first == ["admin"]
    assert second == []
    assert {name: record.password_hash for name, record in repository.by_name.items()} == (
        hashes_after_first
    )


async def test_seed_users_does_not_overwrite_existing_account() -> None:
    """Ein vorhandener Nutzer behält Hash und Rolle; das neue Passwort greift nicht."""
    seed = _seed()
    existing_hash = hash_password("alt-geheim")
    repository = FakeUserRepository(
        [
            UserRecord(
                user_id=1,
                username="admin",
                role="user",
                password_hash=existing_hash,
                disabled=False,
            )
        ]
    )

    created = await seed.seed_users(
        repository,
        [seed.SeedAccount(username="admin", password="neu-geheim", role="admin")],
    )

    assert created == []
    stored = repository.by_name["admin"]
    assert stored.password_hash == existing_hash
    assert stored.role == "user"
    assert verify_password("alt-geheim", stored.password_hash) is True
    assert verify_password("neu-geheim", stored.password_hash) is False


async def test_seed_users_without_accounts_is_noop_and_logs_info(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ohne konfigurierte Konten wird nichts angelegt, aber eine Info-Zeile geloggt."""
    seed = _seed()
    repository = FakeUserRepository()
    logger = logging.getLogger("test.seed.empty")

    with caplog.at_level(logging.INFO, logger="test.seed.empty"):
        created = await seed.seed_users(repository, [], logger=logger)

    assert created == []
    assert repository.create_calls == []
    infos = [record for record in caplog.records if record.levelno == logging.INFO]
    assert len(infos) == 1
    assert infos[0].getMessage()


async def test_seed_users_creates_only_configured_accounts() -> None:
    """Fehlende Einträge in der Konfiguration führen zu keinem Konto."""
    seed = _seed()
    repository = FakeUserRepository()

    created = await seed.seed_users(
        repository,
        [seed.SeedAccount(username="user2", password="user2-geheim", role="user")],
    )

    assert created == ["user2"]
    assert [call[0] for call in repository.create_calls] == ["user2"]
    assert set(repository.by_name) == {"user2"}


async def test_seed_users_never_logs_passwords_or_hashes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Weder Klartext-Passwörter noch gespeicherte Hashes erscheinen im Log."""
    seed = _seed()
    repository = FakeUserRepository()
    logger = logging.getLogger("test.seed.secrets")
    accounts = [
        seed.SeedAccount(username="admin", password="super-geheim", role="admin"),
        seed.SeedAccount(username="user1", password="noch-geheimer", role="user"),
    ]

    with caplog.at_level(logging.DEBUG, logger="test.seed.secrets"):
        # Der No-op-Lauf garantiert mindestens eine Logzeile; sonst wäre die
        # Geheimnis-Prüfung auf einem leeren Log vakuum-grün.
        await seed.seed_users(repository, [], logger=logger)
        await seed.seed_users(repository, accounts, logger=logger)

    assert caplog.text
    assert "super-geheim" not in caplog.text
    assert "noch-geheimer" not in caplog.text
    for stored in (record.password_hash for record in repository.by_name.values()):
        assert stored not in caplog.text


def test_from_env_reads_seed_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    """Die Seed-Passwörter stammen aus der Umgebung; fehlende bleiben ``None``."""
    from services.frontend.config import FrontendSettings

    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "admin-pw")
    monkeypatch.setenv("SEED_USER1_PASSWORD", "user1-pw")
    monkeypatch.delenv("SEED_USER2_PASSWORD", raising=False)

    settings = FrontendSettings.from_env()

    assert settings.seed_admin_password == "admin-pw"
    assert settings.seed_user1_password == "user1-pw"
    assert settings.seed_user2_password is None


def test_seed_accounts_maps_only_configured_accounts_to_roles() -> None:
    """``seed_accounts`` liefert nur konfigurierte Konten mit passender Rolle."""
    seed = _seed()
    from services.frontend.config import FrontendSettings

    settings = FrontendSettings(
        seed_admin_password="admin-pw",
        seed_user2_password="user2-pw",
    )

    accounts = settings.seed_accounts()

    assert len(accounts) == 2
    assert set(accounts) == {
        seed.SeedAccount(username="admin", password="admin-pw", role="admin"),
        seed.SeedAccount(username="user2", password="user2-pw", role="user"),
    }


def test_seed_accounts_is_empty_without_configuration() -> None:
    """Ohne Seed-Passwörter gibt es keine Konten."""
    from services.frontend.config import FrontendSettings

    assert FrontendSettings().seed_accounts() == []


async def test_ensure_schema_and_seed_migrates_before_creating_accounts() -> None:
    """Die Migration läuft vollständig, bevor das erste Konto angelegt wird."""
    seed = _seed()
    events: list[str] = []
    connection: MigrationConnection = RecordingMigrationConnection(events)
    repository = FakeUserRepository(events=events)
    accounts = [
        seed.SeedAccount(username="admin", password="admin-geheim", role="admin"),
        seed.SeedAccount(username="user1", password="user1-geheim", role="user"),
    ]

    await seed.ensure_schema_and_seed(connection, repository, accounts)

    schema_events = [
        index
        for index, event in enumerate(events)
        if event in {"execute", "fetch", "begin", "commit"}
    ]
    create_events = [index for index, event in enumerate(events) if event.startswith("create:")]
    assert schema_events, "ensure_schema hat die Verbindung nie benutzt"
    assert create_events, "es wurde kein Konto angelegt"
    assert max(schema_events) < min(create_events)


async def test_ensure_schema_and_seed_returns_created_names() -> None:
    """Ein erfolgreicher Lauf liefert die Namen der angelegten Konten."""
    seed = _seed()
    events: list[str] = []
    connection: MigrationConnection = RecordingMigrationConnection(events)
    repository = FakeUserRepository(events=events)
    accounts = [
        seed.SeedAccount(username="admin", password="admin-geheim", role="admin"),
        seed.SeedAccount(username="user1", password="user1-geheim", role="user"),
    ]

    created = await seed.ensure_schema_and_seed(connection, repository, accounts)

    assert created == ["admin", "user1"]
    assert [call[0] for call in repository.create_calls] == ["admin", "user1"]
    assert set(repository.by_name) == {"admin", "user1"}


async def test_ensure_schema_and_seed_propagates_migration_failure_without_seeding() -> None:
    """Scheitert ensure_schema, wird kein Konto angelegt und der Fehler propagiert."""
    seed = _seed()
    events: list[str] = []
    connection: MigrationConnection = RecordingMigrationConnection(events, fail=True)
    repository = FakeUserRepository(events=events)

    with pytest.raises(RuntimeError, match="Migration fehlgeschlagen"):
        await seed.ensure_schema_and_seed(
            connection,
            repository,
            [seed.SeedAccount(username="admin", password="admin-geheim", role="admin")],
        )

    assert repository.create_calls == []
    assert not any(event.startswith("create:") for event in events)


async def test_ensure_schema_and_seed_without_accounts_still_migrates() -> None:
    """Auch ohne Konten wird das Schema sichergestellt; angelegt wird nichts."""
    seed = _seed()
    events: list[str] = []
    connection: MigrationConnection = RecordingMigrationConnection(events)
    repository = FakeUserRepository(events=events)

    created = await seed.ensure_schema_and_seed(connection, repository, [])

    assert created == []
    assert repository.create_calls == []
    assert "execute" in events


async def test_ensure_schema_and_seed_continues_after_single_account_error() -> None:
    """Ein Fehler bei einem Konto beendet den Lauf nicht; die übrigen werden angelegt."""
    seed = _seed()
    events: list[str] = []
    connection: MigrationConnection = RecordingMigrationConnection(events)
    repository = FakeUserRepository(events=events, raise_for=["user1"])
    accounts = [
        seed.SeedAccount(username="admin", password="admin-geheim", role="admin"),
        seed.SeedAccount(username="user1", password="user1-geheim", role="user"),
        seed.SeedAccount(username="user2", password="user2-geheim", role="user"),
    ]

    created = await seed.ensure_schema_and_seed(connection, repository, accounts)

    assert created == ["admin", "user2"]
    assert [call[0] for call in repository.create_calls] == ["admin", "user1", "user2"]
    assert set(repository.by_name) == {"admin", "user2"}
