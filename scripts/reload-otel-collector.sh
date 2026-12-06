#!/usr/bin/env bash
# Linting: shellcheck scripts/reload-otel-collector.sh
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats, podman
#
# Validiert die Collector-Konfiguration in einem Wegwerf-Container und sendet
# erst danach SIGHUP an den laufenden otel-collector. Eine fehlerhafte
# Bearbeitung kann den laufenden Collector dadurch nicht abstuerzen: Der
# Collector liest die Konfiguration bei SIGHUP erneut ein, aber nur nachdem
# `validate` sie als gueltig bestaetigt hat.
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
readonly SECRETS_FILE="${GIT_ROOT}/config/local-secrets.conf"
readonly OTEL_DIR="${GIT_ROOT}/services/otel"
readonly OTEL_CONFIG_NAME="otel-collector-config.yaml"
readonly COLLECTOR_IMAGE="docker.io/otel/opentelemetry-collector-contrib:0.114.0"

export TMPDIR="${MAIN_ROOT}/tmp"
mkdir -p "${TMPDIR}"

usage() {
  cat <<'USAGE'
Verwendung: scripts/reload-otel-collector.sh

  Validiert services/otel/otel-collector-config.yaml in einem temporaeren
  Collector-Container und sendet anschliessend SIGHUP an den laufenden
  otel-collector, damit er die Konfiguration ohne Neustart neu einliest.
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

if [[ ! -f "${SECRETS_FILE}" ]]; then
  printf 'FEHLER: %s fehlt. Mit scripts/stack-up.sh --init-local-secrets erzeugen.\n' \
    "${SECRETS_FILE}" >&2
  exit 1
fi

printf 'Validiere %s mit dem Collector-Image ...\n' "${OTEL_CONFIG_NAME}"
# Bewusst ohne ":Z": Ein relabelndes Wegwerf-Mount wuerde die SELinux-MCS-
# Kategorie des Verzeichnisses stehlen und dem laufenden Collector den Zugriff
# entziehen. label=disable erlaubt das Lesen, ohne die Live-Labels zu aendern.
podman run --rm \
  --security-opt label=disable \
  --env-file "${SECRETS_FILE}" \
  -v "${OTEL_DIR}:/etc/otelcol-contrib:ro" \
  "${COLLECTOR_IMAGE}" \
  validate --config="/etc/otelcol-contrib/${OTEL_CONFIG_NAME}"

container_name="$(podman ps --filter name=otel-collector --format '{{.Names}}' | head -n 1)"
if [[ -z "${container_name}" ]]; then
  printf 'FEHLER: Kein laufender otel-collector-Container gefunden.\n' >&2
  exit 1
fi

printf 'Sende SIGHUP an %s ...\n' "${container_name}"
podman kill --signal=HUP "${container_name}"
printf 'Konfiguration live neu geladen (ohne Container-Neustart).\n'
