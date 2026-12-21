#!/usr/bin/env bash
# Linting: shellcheck scripts/stack-down.sh
# Testing: shellcheck scripts/stack-down.sh
# Frameworks: shellcheck, podman-compose
#
# Baut den Podman-Compose-Stack sauber ab. Mit --volumes wird zusaetzlich das
# Named Volume calc_pgdata entfernt, damit der naechste Lauf mit einer frischen
# Datenbank startet.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/lib/common.sh"
resolve_project_paths

readonly COMPOSE_FILE="${GIT_ROOT}/podman-compose.yml"
readonly SECRETS_FILE="${GIT_ROOT}/config/local-secrets.conf"
readonly PROJECT_NAME="verteilter-taschenrechner"

remove_volumes=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    --volumes)
      remove_volumes=true
      ;;
    -h | --help)
      cat <<'USAGE'
Verwendung: scripts/stack-down.sh [--volumes]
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

if [[ -f "${SECRETS_FILE}" ]]; then
  set -a
  # shellcheck source=/dev/null
  source "${SECRETS_FILE}"
  set +a
else
  export LOOPBACK_BIND="127.0.0.1"
  export WEBUI_PORT="8110"
fi

compose_args=(-f "${COMPOSE_FILE}" -p "${PROJECT_NAME}" down --remove-orphans)
if [[ "${remove_volumes}" == true ]]; then
  compose_args+=(-v)
fi

printf 'Baue Stack ab (Projekt %s) ...\n' "${PROJECT_NAME}"
podman-compose "${compose_args[@]}"
printf 'Stack wurde abgebaut.\n'
