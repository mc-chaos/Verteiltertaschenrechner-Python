#!/usr/bin/env bash
# Linting: shellcheck scripts/run-e2e.sh
# Testing: scripts/run-e2e.sh
# Frameworks: shellcheck, podman-compose, pytest, playwright
#
# Baut den kompletten Stack frisch auf, fuehrt die Playwright-E2E-Suite gegen
# http://localhost:8080 aus und baut den Stack per trap wieder ab. Mit
# --keep-up bleibt der Stack nach dem Lauf stehen.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GIT_ROOT="$(git -C "${SCRIPT_DIR}" rev-parse --show-toplevel)"
COMMON_DIR="$(git -C "${GIT_ROOT}" rev-parse --git-common-dir)"
case "${COMMON_DIR}" in
  /*) ;;
  *) COMMON_DIR="${GIT_ROOT}/${COMMON_DIR}" ;;
esac
MAIN_ROOT="$(cd "${COMMON_DIR}/.." && pwd -P)"
readonly SCRIPT_DIR GIT_ROOT MAIN_ROOT
readonly STACK_UP="${GIT_ROOT}/scripts/stack-up.sh"
readonly STACK_DOWN="${GIT_ROOT}/scripts/stack-down.sh"
readonly PYTEST="${GIT_ROOT}/.venv/bin/pytest"
readonly SECRETS_FILE="${GIT_ROOT}/config/local-secrets.conf"

# 100 % projektlokal: Haupt-Checkout/tmp ist kurz genug fuer AF_UNIX-Sockets.
export TMPDIR="${MAIN_ROOT}/tmp"
export UV_CACHE_DIR="${TMPDIR}/uv-cache"
mkdir -p "${TMPDIR}" "${TMPDIR}/ce2e" "${UV_CACHE_DIR}"

keep_up=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --keep-up)
      keep_up=true
      ;;
    -h | --help)
      cat <<'USAGE'
Verwendung: scripts/run-e2e.sh [--keep-up]
USAGE
      exit 0
      ;;
    *)
      printf 'FEHLER: Unbekannte Option: %s\n' "$1" >&2
      exit 2
      ;;
  esac
  shift
done

cleanup() {
  local status=$?
  trap - EXIT
  if [[ "${keep_up}" == true ]]; then
    printf 'Stack bleibt auf Wunsch stehen. Telemetrie: podman attach calc-oteltui\n'
  else
    "${STACK_DOWN}" --volumes >/dev/null 2>&1 || true
  fi
  exit "${status}"
}
trap cleanup EXIT

# Frischer Zustand fuer eine deterministische Historie.
"${STACK_DOWN}" --volumes >/dev/null 2>&1 || true

"${STACK_UP}" --init-local-secrets

# WEBUI_PORT (und weitere Werte) fuer den E2E-Test exportieren; stack-up.sh hat
# die Datei bei Bedarf gerade erzeugt.
if [[ -f "${SECRETS_FILE}" ]]; then
  set -a
  # shellcheck source=/dev/null
  source "${SECRETS_FILE}"
  set +a
fi

CALC_RUN_E2E=1 TMPDIR="${TMPDIR}" "${PYTEST}" "${GIT_ROOT}/tests/e2e" -v

printf '\nLaufende Stack-Container:\n'
podman ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
