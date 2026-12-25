#!/usr/bin/env bash
# Linting: shellcheck scripts/db-test.sh
# Testing: scripts/db-test.sh
# Frameworks: shellcheck, podman, pytest, postgresql
#
# Startet eine Wegwerf-PostgreSQL (postgres:16.6) unter tmp/db-test/data,
# wartet per pg_isready auf Bereitschaft, fuehrt alle DB-Integrationstests
# (tests/integration/test_db_migrations_real.py,
# tests/integration/test_db_history_lifetime.py) gegen sie aus und raeumt
# Container und Datenverzeichnis per trap wieder ab.
#
# Aufruf: scripts/db-test.sh
# Der Host-Port ist standardmaessig 55432 und laesst sich per DB_TEST_PORT
# ueberschreiben, falls ein fremder Container den Port bereits belegt.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/common.sh
# shellcheck disable=SC1091
source "${SCRIPT_DIR}/lib/common.sh"
resolve_project_paths

readonly IMAGE="postgres:16.6"
readonly CONTAINER="calc-db-test-$$"
readonly HOST_PORT="${DB_TEST_PORT:-55432}"
readonly DB_USER="calc"
readonly DB_PASSWORD="dummy-password"
readonly DB_NAME="calc_test"
readonly WORK_DIR="${TMPDIR}/db-test"
readonly DATA_DIR="${WORK_DIR}/data"
readonly PYTEST="${GIT_ROOT}/.venv/bin/pytest"
readonly TEST_FILES=(
  "${GIT_ROOT}/tests/integration/test_db_migrations_real.py"
  "${GIT_ROOT}/tests/integration/test_db_history_lifetime.py"
)
readonly DSN="postgresql://${DB_USER}:${DB_PASSWORD}@127.0.0.1:${HOST_PORT}/${DB_NAME}"

cleanup() {
  local status=$?
  trap - EXIT
  # Nur den eigenen Container und die dokumentierten Wegwerf-Pfade anfassen.
  podman rm -f "${CONTAINER}" >/dev/null 2>&1 || true
  rm -rf -- "${WORK_DIR}"
  exit "${status}"
}
trap cleanup EXIT

# Frischer Zustand: Reste eines abgebrochenen Laufs auf den dokumentierten
# Pfaden entfernen, fremde Container bleiben unberuehrt.
podman rm -f "${CONTAINER}" >/dev/null 2>&1 || true
rm -rf -- "${WORK_DIR}"
mkdir -p "${DATA_DIR}"

podman run --detach \
  --name "${CONTAINER}" \
  --userns=keep-id:uid=999,gid=999 \
  --publish "127.0.0.1:${HOST_PORT}:5432" \
  --env "POSTGRES_USER=${DB_USER}" \
  --env "POSTGRES_PASSWORD=${DB_PASSWORD}" \
  --env "POSTGRES_DB=${DB_NAME}" \
  --volume "${DATA_DIR}:/var/lib/postgresql/data:Z" \
  "${IMAGE}" >/dev/null

# Auf Bereitschaft warten (pg_isready im Container), hoechstens 60 Sekunden.
ready=false
for _ in $(seq 1 60); do
  if podman exec "${CONTAINER}" pg_isready -U "${DB_USER}" -d "${DB_NAME}" >/dev/null 2>&1; then
    ready=true
    break
  fi
  if [[ "$(podman inspect -f '{{.State.Running}}' "${CONTAINER}" 2>/dev/null)" != "true" ]]; then
    printf 'FEHLER: Wegwerf-Postgres ist vorzeitig beendet.\n' >&2
    podman logs "${CONTAINER}" >&2 || true
    exit 1
  fi
  sleep 1
done
if [[ "${ready}" != true ]]; then
  printf 'FEHLER: Wegwerf-Postgres wurde nicht bereit.\n' >&2
  podman logs "${CONTAINER}" >&2 || true
  exit 1
fi

CALC_TEST_DATABASE_URL="${DSN}" "${PYTEST}" "${TEST_FILES[@]}" -q
