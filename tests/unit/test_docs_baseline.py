# Linting: ruff check tests/unit/test_docs_baseline.py
# Testing: pytest tests/unit/test_docs_baseline.py
# Frameworks: pytest

"""Baseline-Tests für Projekt- und Governance-Dokumente nach Restart v2."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

REQUIRED_FILES = (
    "AGENTS.md",
    "docs/index.md",
    "docs/SPECS.md",
    "docs/superpowers/specs/2026-12-06-verteilter-taschenrechner-design.md",
    "docs/superpowers/specs/2026-12-09-calcops-design.md",
    "docs/superpowers/specs/2026-12-15-auth-multiuser-design.md",
    "backlog/config.yml",
)


def test_baseline_governance_files_exist() -> None:
    """Prüft, dass die Projektbasis nach dem Reset erhalten geblieben ist."""
    missing = [relative for relative in REQUIRED_FILES if not (REPO_ROOT / relative).is_file()]
    assert missing == []
