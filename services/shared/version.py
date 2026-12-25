#!/usr/bin/env python3
# Linting: ruff check services/shared/version.py
# Testing: pytest tests/unit/test_api_version.py
# Frameworks: ruff, pytest
"""Gemeinsame API-Version aller FastAPI-Services.

Die Version entspricht der Projektversion in ``pyproject.toml`` und wird bei
Releases dort und hier gemeinsam gepflegt.
"""

API_VERSION = "0.1.0"
