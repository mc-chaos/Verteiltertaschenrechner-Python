#!/usr/bin/env python3
# Linting: ruff check services/frontend/auth_deps.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest, fastapi

"""Gemeinsame Auth-Dependencies des Frontend-BFF.

Das Modul bündelt die Session-, CSRF- und Admin-Prüfungen für die Browser-API
als eigenständige Funktionen, damit die Berechnungs- und OTel-Routen sie ohne
Duplikation nutzen können. Die Fehlermeldungen und Header stammen aus dem
Auth-Vertrag (``auth_api.py``).
"""

from __future__ import annotations

from typing import Final

from fastapi import HTTPException, Request

from services.frontend.auth.sessions import SessionIdentity, SessionStoreProtocol
from services.frontend.auth_api import (
    ADMIN_REQUIRED_DETAIL,
    CSRF_INVALID_DETAIL,
    NOT_AUTHENTICATED_DETAIL,
    SESSION_COOKIE_NAME,
)

_UNAUTHORIZED_HEADERS: Final[dict[str, str]] = {"WWW-Authenticate": "Session"}


async def require_session(
    session_store: SessionStoreProtocol, request: Request
) -> tuple[str, SessionIdentity]:
    """Prüft das Session-Cookie und liefert rohe ID und Identität.

    Args:
        session_store: Der Session-Store des Frontends.
        request: Die eingehende Anfrage.

    Returns:
        Ein Tupel aus roher Session-ID und ``SessionIdentity``.

    Raises:
        HTTPException: Mit ``401`` und ``WWW-Authenticate: Session``, wenn das
            Cookie fehlt oder die Session ungültig ist.
    """
    raw_id = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_id:
        raise HTTPException(
            status_code=401,
            detail=NOT_AUTHENTICATED_DETAIL,
            headers=dict(_UNAUTHORIZED_HEADERS),
        )
    identity = await session_store.get(raw_id)
    if identity is None:
        raise HTTPException(
            status_code=401,
            detail=NOT_AUTHENTICATED_DETAIL,
            headers=dict(_UNAUTHORIZED_HEADERS),
        )
    return raw_id, identity


def require_admin(identity: SessionIdentity) -> None:
    """Prüft, ob die Identität die Rolle ``admin`` trägt.

    Args:
        identity: Die aus der Session abgeleitete Identität.

    Raises:
        HTTPException: Mit ``403``, wenn die Rolle nicht ``admin`` ist.
    """
    if identity.role != "admin":
        raise HTTPException(status_code=403, detail=ADMIN_REQUIRED_DETAIL)


async def require_csrf(
    session_store: SessionStoreProtocol, request: Request, identity: SessionIdentity
) -> None:
    """Prüft das CSRF-Token (Double-Submit) gegen die Session.

    Args:
        session_store: Der Session-Store des Frontends.
        request: Die eingehende Anfrage.
        identity: Die aus der Session abgeleitete Identität.

    Raises:
        HTTPException: Mit ``403``, wenn der ``X-CSRF-Token``-Header fehlt oder
            nicht zum serverseitigen Secret passt.
    """
    header = request.headers.get("X-CSRF-Token")
    if not await session_store.validate_csrf(header, identity):
        raise HTTPException(status_code=403, detail=CSRF_INVALID_DETAIL)
