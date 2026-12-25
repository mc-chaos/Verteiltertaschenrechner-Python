#!/usr/bin/env bash
# Linting: shellcheck scripts/run-robot.sh
# Testing: scripts/run-robot.sh
# Frameworks: shellcheck, podman-compose, robotframework
#
# Baut den kompletten Stack frisch auf, fuehrt die Robot-Framework-Suite gegen
# die laufende WebUI aus und baut den Stack per trap wieder ab. Mit
# --keep-up bleibt der Stack nach dem Lauf stehen. Der Exit-Status des
# Robot-Laufs wird durchgereicht.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/lib/common.sh"
resolve_project_paths

mkdir -p "${TMPDIR}/robot"
readonly STACK_UP="${GIT_ROOT}/scripts/stack-up.sh"
readonly STACK_DOWN="${GIT_ROOT}/scripts/stack-down.sh"
readonly PYTHON="${GIT_ROOT}/.venv/bin/python"
readonly SECRETS_FILE="${GIT_ROOT}/config/local-secrets.conf"
readonly ROBOT_SUITE="${GIT_ROOT}/tests/robot"

keep_up=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --keep-up)
      keep_up=true
      ;;
    -h | --help)
      cat <<'USAGE'
Verwendung: scripts/run-robot.sh [--keep-up]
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

if [[ ! -d "${ROBOT_SUITE}" ]]; then
  printf 'FEHLER: Robot-Suite fehlt: %s\n' "${ROBOT_SUITE}" >&2
  exit 2
fi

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

# Frischer Zustand fuer deterministische Auth-Flows (z. B. getrennte History).
"${STACK_DOWN}" --volumes >/dev/null 2>&1 || true

"${STACK_UP}" --rebuild --init-local-secrets

# WEBUI_PORT (und weitere Werte) fuer die Robot-Suite exportieren; stack-up.sh
# hat die Datei bei Bedarf gerade erzeugt.
if [[ -f "${SECRETS_FILE}" ]]; then
  set -a
  # shellcheck source=/dev/null
  source "${SECRETS_FILE}"
  set +a
fi

export CALC_RUN_ROBOT=1
"${PYTHON}" -m robot --outputdir "${TMPDIR}/robot" "${ROBOT_SUITE}"

printf '\nLaufende Stack-Container:\n'
podman ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
