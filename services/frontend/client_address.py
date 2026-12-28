#!/usr/bin/env python3
# Linting: ruff check services/frontend/client_address.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest

"""Auflösung der Client-Adresse hinter dem Reverse-Proxy.

``X-Forwarded-For`` gilt nur, wenn die direkte Peer-Adresse zum
vertrauenswürdigen Proxy auflöst und der Header genau eine gültige IP enthält.
In allen anderen Fällen bleibt die Peer-Adresse maßgeblich.
"""

from __future__ import annotations

from typing import Final

_TASK_MARKER: Final[str] = "TASK-60: noch nicht implementiert"


def resolve_client_address(
    peer_host: str | None,
    forwarded_for: str | None,
    *,
    trusted_proxy_host: str,
) -> str:
    """Liefert die maßgebliche Client-Adresse hinter dem Proxy.

    Args:
        peer_host: Die direkte Peer-Adresse der Verbindung.
        forwarded_for: Der rohe ``X-Forwarded-For``-Header.
        trusted_proxy_host: Der vertrauenswürdige Proxy-Hostname.

    Returns:
        Die gültige IP aus ``forwarded_for``, die Peer-Adresse oder
        ``"unknown"``, wenn keine Adresse vorliegt.

    Beispiel:
        >>> resolve_client_address(None, None, trusted_proxy_host="webui")
        'unknown'
    """
    raise NotImplementedError(_TASK_MARKER)
