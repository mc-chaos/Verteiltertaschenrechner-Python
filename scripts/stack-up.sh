#!/usr/bin/env bash
# Linting: shellcheck scripts/stack-up.sh
# Testing: shellcheck scripts/stack-up.sh; scripts/run-e2e.sh
# Frameworks: shellcheck, podman-compose
#
# Startet den kompletten Podman-Compose-Stack. Ohne gueltige lokale
# Konfiguration bricht das Skript fail-fast ab; mit --init-local-secrets werden
# zufaellige lokale Passwoerter unter config/local-secrets.conf (chmod 600)
# erzeugt. Vorhandene Images werden wiederverwendet (podman-compose baut nur
# fehlende Images); --rebuild erzwingt einen Neubau aller Images. Anschliessend
# wird bis zu 90 Sekunden auf /api/health gewartet.
set -euo pipefail

# Pfade bewusst lokal aufgeloest statt ueber scripts/lib/common.sh:
# tests/unit/test_stack_up_secrets.bats kopiert dieses Skript als Einzeldatei
# in eine Sandbox, in der die Bibliothek nicht existiert.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GIT_ROOT="$(git -C "${SCRIPT_DIR}" rev-parse --show-toplevel)"
COMMON_DIR="$(git -C "${GIT_ROOT}" rev-parse --git-common-dir)"
case "${COMMON_DIR}" in
  /*) ;;
  *) COMMON_DIR="${GIT_ROOT}/${COMMON_DIR}" ;;
esac
MAIN_ROOT="$(cd "${COMMON_DIR}/.." && pwd -P)"
readonly SCRIPT_DIR GIT_ROOT MAIN_ROOT
readonly COMPOSE_FILE="${GIT_ROOT}/podman-compose.yml"
readonly SECRETS_FILE="${GIT_ROOT}/config/local-secrets.conf"
readonly PROJECT_NAME="verteilter-taschenrechner"
readonly HEALTH_TIMEOUT_DEFAULT=90

# Der Haupt-Checkout-Pfad ist kurz genug fuer AF_UNIX-Sockets; alle
# Build-/Test-Artefakte bleiben zu 100 % unter Verteilter-Taschenrechner-Python/tmp.
export TMPDIR="${MAIN_ROOT}/tmp"
export UV_CACHE_DIR="${TMPDIR}/uv-cache"
mkdir -p "${TMPDIR}" "${UV_CACHE_DIR}"

# Rootless Podman (pasta): mappt host.containers.internal auf das Host-Loopback,
# damit otel-mcp strikt an Loopback gebunden bleiben kann (kein 0.0.0.0 noetig).
PASTA_CONF="${TMPDIR}/containers-pasta.conf"
PASTA_GW_PREFIX="169.254"
printf '[network]\npasta_options = ["--map-host-loopback", "%s.1.2"]\n' "${PASTA_GW_PREFIX}" >"${PASTA_CONF}"
export CONTAINERS_CONF_OVERRIDE="${PASTA_CONF}"

init_secrets=false
rebuild=false
health_timeout="${HEALTH_TIMEOUT_DEFAULT}"

usage() {
  cat <<'USAGE'
Verwendung: scripts/stack-up.sh [--init-local-secrets] [--rebuild] [--timeout SEKUNDEN]

  --init-local-secrets  Erzeugt fehlende lokale Secrets mit Zufallswerten.
  --rebuild             Baut alle Images vor dem Start neu (podman-compose --build).
  --timeout SEKUNDEN    Wartezeit auf /api/health (Standard: 90).
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --init-local-secrets)
      init_secrets=true
      ;;
    --rebuild)
      rebuild=true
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

if [[ ! "${health_timeout}" =~ ^[0-9]+$ ]] || ((health_timeout < 1)); then
  printf 'FEHLER: --timeout muss eine positive Ganzzahl sein: %s\n' \
    "${health_timeout}" >&2
  exit 2
fi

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
    printf 'WEBUI_PORT=8110\n'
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

# Ergaenzt einen Key nur, wenn er fehlt; vorhandene Werte bleiben unveraendert.
ensure_secret_key() {
  local key="$1"
  local value="$2"
  if ! grep -q "^${key}=" "${SECRETS_FILE}"; then
    printf '%s=%s\n' "${key}" "${value}" >>"${SECRETS_FILE}"
  fi
}

complete_local_secrets() {
  umask 077
  ensure_secret_key OTLP_CLIENT_ID 'local-dev-otlp-client'
  ensure_secret_key OTLP_CLIENT_SECRET "$(random_hex)"
  ensure_secret_key SEED_ADMIN_PASSWORD "$(random_hex)"
  ensure_secret_key SEED_USER1_PASSWORD "$(random_hex)"
  ensure_secret_key SEED_USER2_PASSWORD "$(random_hex)"
  chmod 600 "${SECRETS_FILE}"
}

# Erzeugt fehlende lokale TLS-Dateien fuer den OTLP-Endpunkt. Vorhandene
# Zertifikate/Schluessel werden nur behalten, wenn sie noch ausreichend gueltig
# sind (mindestens 48 h Restlaufzeit); sonst werden sie neu erzeugt. Neue
# Zertifikate gelten 30 Tage. Der CA-Schluessel bleibt host-only unter
# tmp/otlp-tls-private; gemountet werden nur ca.crt (Sender) bzw. das
# Server-Zertifikat samt Schluessel (Collector) unter ${OTLP_TLS_DIR}/ca bzw.
# ${OTLP_TLS_DIR}/server. OTLP_TLS_DIR wird an podman-compose exportiert, damit
# die Mounts auch aus einem verlinkten Worktree auf das Haupt-Checkout zeigen.
ensure_otlp_tls() {
  local tls_dir="${OTLP_TLS_DIR}"
  local ca_dir="${tls_dir}/ca"
  local server_dir="${tls_dir}/server"
  local private_dir="${TMPDIR}/otlp-tls-private"
  local ca_key="${private_dir}/ca.key"
  local ca_crt="${tls_dir}/ca.crt"
  local server_key="${tls_dir}/server.key"
  local server_crt="${tls_dir}/server.crt"
  local server_csr="${tls_dir}/server.csr"
  local ext_file="${tls_dir}/server.ext"
  local renew_threshold=172800
  local validity_days=30
  local ca_changed=false
  local renew_server=false

  if ! command -v openssl >/dev/null 2>&1; then
    printf 'WARNUNG: openssl fehlt; TLS-Dateien unter %s wurden nicht erzeugt.\n' \
      "${tls_dir}" >&2
    return 0
  fi
  mkdir -p "${tls_dir}" "${ca_dir}" "${server_dir}" "${private_dir}"
  chmod 700 "${private_dir}"

  # Migration: der CA-Schluessel lag frueher direkt im Mount-Verzeichnis.
  if [[ ! -f "${ca_key}" && -f "${tls_dir}/ca.key" ]]; then
    mv "${tls_dir}/ca.key" "${ca_key}"
  fi

  # CA nur behalten, solange sie noch ausreichend gueltig ist.
  if [[ -f "${ca_crt}" ]] && ! openssl x509 -in "${ca_crt}" -noout \
    -checkend "${renew_threshold}" >/dev/null 2>&1; then
    rm -f "${ca_key}" "${ca_crt}"
  fi

  if [[ ! -f "${ca_key}" || ! -f "${ca_crt}" ]]; then
    openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days "${validity_days}" \
      -keyout "${ca_key}" -out "${ca_crt}" \
      -subj '/CN=calc-local-ca' \
      -addext 'basicConstraints=critical,CA:TRUE' \
      -addext 'keyUsage=critical,keyCertSign,cRLSign' >/dev/null 2>&1
    ca_changed=true
  fi

  # Server-Zertifikat erneuern, wenn die CA gewechselt hat oder das Zertifikat
  # bald ablaeuft.
  if [[ "${ca_changed}" == true ]]; then
    renew_server=true
  elif [[ -f "${server_crt}" ]] && ! openssl x509 -in "${server_crt}" -noout \
    -checkend "${renew_threshold}" >/dev/null 2>&1; then
    renew_server=true
  fi
  if [[ ! -f "${server_key}" || ! -f "${server_crt}" ]]; then
    renew_server=true
  fi

  if [[ "${renew_server}" == true ]]; then
    rm -f "${server_key}" "${server_crt}" "${server_csr}"
    cat >"${ext_file}" <<'EOF'
basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:otel-collector,DNS:frontend,DNS:localhost,IP:127.0.0.1
EOF
    openssl req -newkey rsa:2048 -nodes -sha256 \
      -keyout "${server_key}" -out "${server_csr}" \
      -subj '/CN=otel-collector' >/dev/null 2>&1
    openssl x509 -req -sha256 -days "${validity_days}" -in "${server_csr}" \
      -CA "${ca_crt}" -CAkey "${ca_key}" -CAcreateserial \
      -out "${server_crt}" -extfile "${ext_file}" >/dev/null 2>&1
    rm -f "${server_csr}" "${ext_file}"
  fi

  chmod 600 "${ca_key}" "${server_key}"
  chmod 644 "${ca_crt}" "${server_crt}"

  # Nur diese Kopien werden gemountet: Sender sehen ausschliesslich ca.crt,
  # der Collector nur Server-Zertifikat und -Schluessel. Alte Kopien zuerst
  # entfernen: nach dem chown auf UID 10001 darf der Host-User sie nicht mehr
  # ueberschreiben.
  rm -f "${ca_dir}"/* "${server_dir}"/*
  install -m 644 "${ca_crt}" "${ca_dir}/"
  install -m 644 "${server_crt}" "${server_dir}/"
  install -m 600 "${server_key}" "${server_dir}/"
}

# Erzeugt ein selbstsigniertes TLS-Zertifikat fuer die WebUI unter
# ${WEBUI_TLS_DIR}. Ein vorhandenes, noch ausreichend gueltiges Zertifikat wird
# wiederverwendet; sonst werden Zertifikat und Schluessel neu erzeugt (30 Tage).
# WEBUI_TLS_DIR wird an podman-compose exportiert, damit der Mount auch aus
# einem verlinkten Worktree auf das Haupt-Checkout zeigt.
ensure_webui_tls() {
  local tls_dir="${WEBUI_TLS_DIR}"
  local key_name="server.key"
  local crt_name="server.crt"
  local server_key="${tls_dir}/${key_name}"
  local server_crt="${tls_dir}/${crt_name}"
  local renew_threshold=86400
  local validity_days=30

  if ! command -v openssl >/dev/null 2>&1; then
    printf 'WARNUNG: openssl fehlt; WebUI-TLS-Dateien unter %s wurden nicht erzeugt.\n' \
      "${tls_dir}" >&2
    return 0
  fi
  mkdir -p "${tls_dir}"

  # Zertifikat nur behalten, solange es noch ausreichend gueltig ist.
  if [[ -f "${server_key}" && -f "${server_crt}" ]] &&
    openssl x509 -in "${server_crt}" -noout \
      -checkend "${renew_threshold}" >/dev/null 2>&1; then
    :
  else
    rm -f "${server_key}" "${server_crt}"
    openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days "${validity_days}" \
      -keyout "${server_key}" -out "${server_crt}" \
      -subj '/CN=localhost' \
      -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' >/dev/null 2>&1
  fi

  # nginx laeuft im Container als UID 101 (rootless: Sub-UID). Das Verzeichnis
  # muss fuer ihn durchquerbar sein, sonst scheitert schon das Oeffnen des
  # Zertifikats. Den Schluessel uebergeben wir wie bei den OTLP-TLS-Dateien im
  # User-Namespace an den Container-User; danach ist chmod als Host-User nicht
  # mehr moeglich, daher nur beim frisch erzeugten (host-eigenen) Schluessel.
  chmod 755 "${tls_dir}"
  chmod 644 "${server_crt}"
  if [[ "$(stat -c '%u' "${server_key}")" == "$(id -u)" ]]; then
    chmod 600 "${server_key}"
    if command -v podman >/dev/null 2>&1; then
      if ! podman unshare chown 101:101 "${server_key}"; then
        printf 'WARNUNG: podman unshare chown fuer %s fehlgeschlagen; die WebUI kann den Schluessel evtl. nicht lesen.\n' \
          "${server_key}" >&2
      fi
    fi
  fi
}

# Best-effort: Besitz fuer den Collector-User und SELinux-Label setzen.
# Fehler werden nur gewarnt, damit der lokale Start nicht daran scheitert.
grant_otlp_tls_access() {
  local tls_dir="$1"
  local ca_dir="${tls_dir}/ca"
  local server_dir="${tls_dir}/server"

  # Zuerst labeln, dann chown: nach dem chown gehoeren die Dateien dem
  # Collector-User und chcon als Host-User scheitert mit EPERM.
  if command -v chcon >/dev/null 2>&1; then
    if ! chcon -l s0 -t container_file_t "${ca_dir}" "${server_dir}" \
      "${ca_dir}"/* "${server_dir}"/*; then
      printf 'WARNUNG: SELinux-Label container_file_t fuer %s oder %s konnte nicht gesetzt werden; ohne passendes Label kann der Container die Dateien evtl. nicht lesen.\n' \
        "${ca_dir}" "${server_dir}" >&2
    fi
  else
    printf 'WARNUNG: chcon fehlt; SELinux-Label fuer %s und %s nicht gesetzt.\n' \
      "${ca_dir}" "${server_dir}" >&2
  fi

  if command -v podman >/dev/null 2>&1; then
    if ! podman unshare chown 10001:10001 "${server_dir}"/*; then
      printf 'WARNUNG: podman unshare chown fuer %s fehlgeschlagen; der Collector kann die TLS-Dateien evtl. nicht lesen.\n' \
        "${server_dir}" >&2
    fi
  else
    printf 'WARNUNG: podman fehlt; Besitzer der TLS-Dateien unter %s nicht gesetzt.\n' \
      "${server_dir}" >&2
  fi
}

if [[ "${init_secrets}" == true ]]; then
  mkdir -p "$(dirname "${SECRETS_FILE}")"
  if [[ ! -f "${SECRETS_FILE}" ]] || grep -q '<' "${SECRETS_FILE}"; then
    init_local_secrets
  else
    printf 'Vorhandene lokale Konfiguration wird um fehlende Keys ergaenzt: %s\n' \
      "${SECRETS_FILE}"
  fi
  complete_local_secrets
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
  OTLP_CLIENT_ID
  OTLP_CLIENT_SECRET
  SEED_USER1_PASSWORD
  SEED_ADMIN_PASSWORD
  SEED_USER2_PASSWORD
)
missing_keys=()
for key in "${required_keys[@]}"; do
  if [[ -z "${!key:-}" ]]; then
    missing_keys+=("${key}")
  fi
done
if ((${#missing_keys[@]} > 0)); then
  printf 'FEHLER: Folgende Pflicht-Keys fehlen in %s: %s\n' \
    "${SECRETS_FILE}" "${missing_keys[*]}" >&2
  exit 1
fi

# Die TLS-Dateien entstehen unter MAIN_ROOT/tmp, nicht unter dem Worktree.
# Compose loest relative Mounts aber gegen das Verzeichnis der Compose-Datei
# auf; der absolute Pfad vereinheitlicht beide Wurzeln.
export OTLP_TLS_DIR="${TMPDIR}/otlp-tls"
export WEBUI_TLS_DIR="${TMPDIR}/webui-tls"

compose_args=(-f "${COMPOSE_FILE}" -p "${PROJECT_NAME}")
ensure_otlp_tls
grant_otlp_tls_access "${OTLP_TLS_DIR}"
ensure_webui_tls
up_args=(up -d)
if [[ "${rebuild}" == true ]]; then
  up_args+=(--build)
fi
printf 'Starte Stack mit podman-compose (Projekt %s) ...\n' "${PROJECT_NAME}"
podman-compose "${compose_args[@]}" "${up_args[@]}"

printf 'Warte bis zu %s s auf https://localhost:%s/api/health ...\n' \
  "${health_timeout}" "${WEBUI_PORT}"
deadline=$((SECONDS + health_timeout))
while ((SECONDS < deadline)); do
  if curl --fail --silent --show-error --max-time 2 -k \
    "https://localhost:${WEBUI_PORT}/api/health" >/dev/null 2>&1; then
    printf 'Stack ist bereit: https://localhost:%s\n' "${WEBUI_PORT}"
    podman-compose "${compose_args[@]}" ps
    exit 0
  fi
  sleep 2
done

printf 'FEHLER: Stack wurde innerhalb von %s s nicht bereit.\n' "${health_timeout}" >&2
podman-compose "${compose_args[@]}" ps >&2 || true
podman-compose "${compose_args[@]}" logs --tail=60 >&2 || true
exit 1
