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
GIT_ROOT="$(git -C "${SCRIPT_DIR}" rev-parse --show-toplevel)"
readonly SCRIPT_DIR GIT_ROOT
readonly COMPOSE_FILE="${GIT_ROOT}/podman-compose.yml"
readonly SECRETS_FILE="${GIT_ROOT}/config/local-secrets.conf"
readonly PROJECT_NAME="verteilter-taschenrechner"

export TMPDIR="${GIT_ROOT}/tmp"
export UV_CACHE_DIR="${TMPDIR}/uv-cache"
mkdir -p "${TMPDIR}" "${UV_CACHE_DIR}"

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
  export WEBUI_PORT="8080"
fi

compose_args=(-f "${COMPOSE_FILE}" -p "${PROJECT_NAME}" down --remove-orphans)
if [[ "${remove_volumes}" == true ]]; then
  compose_args+=(-v)
fi

run_compose() {
  # Siehe stack-up.sh: kurzer Default-Pfad fuer den conmon-PTY-Socket.
  env -u TMPDIR podman-compose "$@"
}

printf 'Baue Stack ab (Projekt %s) ...\n' "${PROJECT_NAME}"
run_compose "${compose_args[@]}"
printf 'Stack wurde abgebaut.\n'
