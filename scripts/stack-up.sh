#!/usr/bin/env bash
# Linting: shellcheck scripts/stack-up.sh
# Testing: shellcheck scripts/stack-up.sh; scripts/run-e2e.sh
# Frameworks: shellcheck, podman-compose
#
# Startet den kompletten Podman-Compose-Stack. Ohne gueltige lokale
# Konfiguration bricht das Skript fail-fast ab; mit --init-local-secrets werden
# zufaellige lokale Passwoerter unter config/local-secrets.conf (chmod 600)
# erzeugt. Anschliessend wird bis zu 90 Sekunden auf /api/health gewartet.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GIT_ROOT="$(git -C "${SCRIPT_DIR}" rev-parse --show-toplevel)"
readonly SCRIPT_DIR GIT_ROOT
readonly COMPOSE_FILE="${GIT_ROOT}/podman-compose.yml"
readonly SECRETS_FILE="${GIT_ROOT}/config/local-secrets.conf"
readonly PROJECT_NAME="verteilter-taschenrechner"
readonly HEALTH_TIMEOUT_DEFAULT=90

export TMPDIR="${GIT_ROOT}/tmp"
export UV_CACHE_DIR="${TMPDIR}/uv-cache"
mkdir -p "${TMPDIR}" "${UV_CACHE_DIR}"

init_secrets=false
health_timeout="${HEALTH_TIMEOUT_DEFAULT}"

usage() {
  cat <<'USAGE'
Verwendung: scripts/stack-up.sh [--init-local-secrets] [--timeout SEKUNDEN]

  --init-local-secrets  Erzeugt fehlende lokale Secrets mit Zufallswerten.
  --timeout SEKUNDEN    Wartezeit auf /api/health (Standard: 90).
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --init-local-secrets)
      init_secrets=true
      ;;
    --timeout)
      if [[ $# -lt 2 ]]; then
        printf 'FEHLER: --timeout erwartet einen Wert.\n' >&2
        exit 2
      fi
      health_timeout="$2"
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      printf 'FEHLER: Unbekannte Option: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

run_compose() {
  # Der PTY-Socket von conmon (oteltui laeuft mit tty) wuerde unter dem langen
  # Worktree-Pfad das Unix-Socket-Limit des Kernels ueberschreiten. Podman
  # verwendet fuer diesen Laufzeit-Socket deshalb seinen kurzen Default-Pfad;
  # die projektlokalen Build-/Test-Artefakte bleiben weiterhin unter tmp/.
  env -u TMPDIR podman-compose "$@"
}

random_hex() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex 16
  else
    od -An -N16 -tx1 /dev/urandom | tr -d ' \n'
  fi
}

resolve_loopback() {
  local resolved=""
  if command -v getent >/dev/null 2>&1; then
    resolved="$(getent ahostsv4 localhost | awk 'NR==1{print $1}')"
  fi
  if [[ -z "${resolved}" ]]; then
    resolved="127.0.0.1"
  fi
  printf '%s' "${resolved}"
}

init_local_secrets() {
  umask 077
  local loopback
  loopback="$(resolve_loopback)"
  {
    printf 'LOOPBACK_BIND=%s\n' "${loopback}"
    printf 'WEBUI_PORT=8080\n'
    printf 'POSTGRES_USER=calculator\n'
    printf 'POSTGRES_PASSWORD=%s\n' "$(random_hex)"
    printf 'POSTGRES_DB=calculator\n'
    printf 'OTEL_MONITOR_USER=otel_monitor\n'
    printf 'OTEL_MONITOR_PASSWORD=%s\n' "$(random_hex)"
    printf 'REDIS_PASSWORD=%s\n' "$(random_hex)"
  } >"${SECRETS_FILE}"
  chmod 600 "${SECRETS_FILE}"
  printf 'Lokale Konfiguration erzeugt: %s (chmod 600)\n' "${SECRETS_FILE}"
}

if [[ "${init_secrets}" == true ]]; then
  if [[ ! -f "${SECRETS_FILE}" ]] || grep -q '<' "${SECRETS_FILE}"; then
    mkdir -p "$(dirname "${SECRETS_FILE}")"
    init_local_secrets
  else
    printf 'Vorhandene lokale Konfiguration bleibt unveraendert: %s\n' "${SECRETS_FILE}"
  fi
fi

if [[ ! -f "${SECRETS_FILE}" ]]; then
  printf 'FEHLER: %s fehlt. Mit --init-local-secrets erzeugen.\n' "${SECRETS_FILE}" >&2
  exit 1
fi

if grep -q '<' "${SECRETS_FILE}"; then
  printf 'FEHLER: %s enthaelt noch Platzhalter. Mit --init-local-secrets erzeugen.\n' \
    "${SECRETS_FILE}" >&2
  exit 1
fi

set -a
# shellcheck source=/dev/null
source "${SECRETS_FILE}"
set +a

required_keys=(
  LOOPBACK_BIND
  WEBUI_PORT
  POSTGRES_USER
  POSTGRES_PASSWORD
  POSTGRES_DB
  OTEL_MONITOR_USER
  OTEL_MONITOR_PASSWORD
  REDIS_PASSWORD
)
for key in "${required_keys[@]}"; do
  if [[ -z "${!key:-}" ]]; then
    printf 'FEHLER: %s ist in %s nicht gesetzt.\n' "${key}" "${SECRETS_FILE}" >&2
    exit 1
  fi
done

compose_args=(-f "${COMPOSE_FILE}" -p "${PROJECT_NAME}")
printf 'Starte Stack mit podman-compose (Projekt %s) ...\n' "${PROJECT_NAME}"
run_compose "${compose_args[@]}" up -d --build

printf 'Warte bis zu %s s auf http://localhost:%s/api/health ...\n' \
  "${health_timeout}" "${WEBUI_PORT}"
deadline=$((SECONDS + health_timeout))
while ((SECONDS < deadline)); do
  if curl --fail --silent --show-error --max-time 2 \
    "http://localhost:${WEBUI_PORT}/api/health" >/dev/null 2>&1; then
    printf 'Stack ist bereit: http://localhost:%s\n' "${WEBUI_PORT}"
    run_compose "${compose_args[@]}" ps
    exit 0
  fi
  sleep 2
done

printf 'FEHLER: Stack wurde innerhalb von %s s nicht bereit.\n' "${health_timeout}" >&2
run_compose "${compose_args[@]}" ps >&2 || true
run_compose "${compose_args[@]}" logs --tail=60 >&2 || true
exit 1
