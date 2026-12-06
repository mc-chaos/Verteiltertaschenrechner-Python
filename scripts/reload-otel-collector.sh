#!/usr/bin/env bash
# Linting: shellcheck scripts/reload-otel-collector.sh
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats, podman
#
# Validiert die Collector-Konfiguration direkt im laufenden Container und sendet
# erst danach SIGHUP. Eine fehlerhafte Bearbeitung kann den Collector dadurch
# nicht abstuerzen: Der Collector liest die Konfiguration bei SIGHUP erneut ein,
# aber nur nachdem `validate` sie im selben Container als gueltig bestaetigt hat.
# Der `exec` beweist zugleich, dass der laufende Container die aktualisierte
# Datei unter /etc/otelcol-contrib/ tatsaechlich sieht.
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
readonly OTEL_CONFIG_PATH="/etc/otelcol-contrib/otel-collector-config.yaml"

export TMPDIR="${MAIN_ROOT}/tmp"
mkdir -p "${TMPDIR}"

usage() {
  cat <<'USAGE'
Verwendung: scripts/reload-otel-collector.sh

  Validiert services/otel/otel-collector-config.yaml direkt im laufenden
  otel-collector-Container und sendet anschliessend SIGHUP, damit er die
  Konfiguration ohne Neustart neu einliest.
USAGE
}

if [[ $# -gt 0 ]]; then
  case "$1" in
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
fi

container_name="$(podman ps --filter name=otel-collector --format '{{.Names}}' | head -n 1)"
if [[ -z "${container_name}" ]]; then
  printf 'FEHLER: Kein laufender otel-collector-Container gefunden.\n' >&2
  exit 1
fi

printf 'Validiere %s in %s ...\n' "${OTEL_CONFIG_PATH}" "${container_name}"
podman exec "${container_name}" \
  /otelcol-contrib validate --config="${OTEL_CONFIG_PATH}"

printf 'Sende SIGHUP an %s ...\n' "${container_name}"
podman kill --signal=HUP "${container_name}"
printf 'Konfiguration live neu geladen (ohne Container-Neustart).\n'
