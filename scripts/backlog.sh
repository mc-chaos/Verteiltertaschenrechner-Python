#!/usr/bin/env bash
# Linting: shellcheck scripts/backlog.sh
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats
#
# Wrapper für die backlog-CLI; wechselt in die Git-Wurzel und reicht alle
# Argumente unverändert an `backlog` durch.

set -euo pipefail

git_root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "FEHLER: Kein Git-Repository gefunden; backlog.sh muss aus der Git-Wurzel laufen." >&2
  exit 1
}

cd "$git_root"
exec backlog "$@"
