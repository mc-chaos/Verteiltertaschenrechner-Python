#!/usr/bin/env python3
# Linting: ruff check services/shared/__init__.py
# Testing: pytest tests/unit/
# Frameworks: ruff, pytest
"""Gemeinsamer Domänen-Kern für API-, SOAP- und Observability-Code.

Die zentralen Modelle, Arithmetik-, SOAP- und OTel-Helfer werden hier
gebündelt, damit ``frontend`` und ``backend`` dieselben Typen und
Fehlerklassen nutzen können.
"""
