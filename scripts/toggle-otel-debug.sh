#!/usr/bin/env bash
# Linting: shellcheck scripts/toggle-otel-debug.sh
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats, yamllint, podman
#
# Schaltet den OTLP/HTTP-Debug-Exporter `otlphttp/otel_mcp` (#Debugging
# otel-traces) in services/otel/otel-collector-config.yaml um. Es wird
# ausschliesslich die markierte Toggle-Zeile in der traces-Pipeline
# kommentiert bzw. entkommentiert. Laeuft bereits ein otel-collector-Container,
# wird die Konfiguration anschliessend ueber scripts/reload-otel-collector.sh
# validiert und per SIGHUP live neu geladen (ohne Container-Neustart).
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
readonly CONFIG="${GIT_ROOT}/services/otel/otel-collector-config.yaml"
readonly RELOAD_SCRIPT="${GIT_ROOT}/scripts/reload-otel-collector.sh"
readonly OTEL_MCP_LINE='otlphttp/otel_mcp  #Debugging otel-traces'
readonly ACTIVE_PATTERN="^[[:space:]]*- ${OTEL_MCP_LINE}[[:space:]]*\$"
readonly COMMENTED_PATTERN="^[[:space:]]*# - ${OTEL_MCP_LINE}[[:space:]]*\$"

# 100 % projektlokal: kein System-Temp, keine verstreuten Artefakte.
export TMPDIR="${MAIN_ROOT}/tmp"
mkdir -p "${TMPDIR}"

usage() {
  cat <<'USAGE'
Verwendung: scripts/toggle-otel-debug.sh on|off|status

  on      Aktiviert den markierten otlphttp/otel_mcp-Exporter (#Debugging
          otel-traces). Bei laufendem otel-collector wird die Konfiguration
          sofort per SIGHUP live neu geladen.
  off     Deaktiviert den Exporter wieder (Standardzustand).
  status  Zeigt den aktuellen Zustand (on|off).
  -h, --help  Diese Hilfe.
USAGE
}

die() {
  printf 'FEHLER: %s\n' "$*" >&2
  exit 1
}

current_state() {
  if grep -Eq "${ACTIVE_PATTERN}" "${CONFIG}"; then
    printf 'on'
  elif grep -Eq "${COMMENTED_PATTERN}" "${CONFIG}"; then
    printf 'off'
  else
    die "Markierte Toggle-Zeile in ${CONFIG} nicht gefunden."
  fi
}

reload_if_running() {
  if ! command -v podman >/dev/null 2>&1; then
    return 0
  fi
  local running
  running="$(podman ps --filter name=otel-collector --format '{{.Names}}' 2>/dev/null | head -n 1 || true)"
  if [[ -z "${running}" ]]; then
    printf 'otel-collector laeuft nicht; keine Live-Reload noetig.\n'
    return 0
  fi
  printf 'otel-collector laeuft (%s); lade Konfiguration live neu ...\n' "${running}"
  "${RELOAD_SCRIPT}"
}

validate_yaml() {
  if command -v yamllint >/dev/null 2>&1; then
    (cd "${GIT_ROOT}" && yamllint "${CONFIG}")
  else
    printf 'WARNUNG: yamllint nicht gefunden; YAML-Validierung uebersprungen.\n' >&2
  fi
}

apply_state() {
  local desired="$1"
  local state
  state="$(current_state)"

  if [[ "${state}" == "${desired}" ]]; then
    printf 'otel_mcp-Debug-Exporter ist bereits %s.\n' "${desired}"
    return 0
  fi

  local backup
  backup="$(mktemp "${TMPDIR}/otel-collector-config.XXXXXX")"
  # shellcheck disable=SC2064  # backup path is fixed at trap installation time
  trap "rm -f '${backup}'" EXIT
  cp "${CONFIG}" "${backup}"

  if [[ "${desired}" == "on" ]]; then
    sed -i -E "s|^([[:space:]]*)# - (${OTEL_MCP_LINE})[[:space:]]*\$|\1- \2|" "${CONFIG}"
  else
    sed -i -E "s|^([[:space:]]*)- (${OTEL_MCP_LINE})[[:space:]]*\$|\1# - \2|" "${CONFIG}"
  fi

  if [[ "${desired}" == "on" ]] && ! grep -Eq "${ACTIVE_PATTERN}" "${CONFIG}"; then
    cp "${backup}" "${CONFIG}"
    die "Toggle-Zeile konnte nicht auf 'on' gesetzt werden."
  fi
  if [[ "${desired}" == "off" ]] && ! grep -Eq "${COMMENTED_PATTERN}" "${CONFIG}"; then
    cp "${backup}" "${CONFIG}"
    die "Toggle-Zeile konnte nicht auf 'off' gesetzt werden."
  fi

  if ! validate_yaml; then
    cp "${backup}" "${CONFIG}"
    die "yamllint hat die Aenderung abgelehnt; Konfiguration unveraendert."
  fi

  rm -f "${backup}"
  trap - EXIT

  printf 'otel_mcp-Debug-Exporter: %s\n' "${desired}"
  reload_if_running
}

if [[ $# -ne 1 ]]; then
  usage >&2
  exit 2
fi

case "$1" in
  on)
    apply_state on
    ;;
  off)
    apply_state off
    ;;
  status)
    printf 'otel_mcp-Debug-Exporter: %s\n' "$(current_state)"
    ;;
  -h | --help)
    usage
    ;;
  *)
    printf 'FEHLER: Unbekanntes Kommando: %s\n' "$1" >&2
    usage >&2
    exit 2
    ;;
esac
