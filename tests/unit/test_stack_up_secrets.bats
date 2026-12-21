# Linting: shellcheck tests/unit/test_stack_up_secrets.bats
# Testing: bats tests/unit/test_stack_up_secrets.bats
# Frameworks: shellcheck, bats
#
# Prueft scripts/stack-up.sh --init-local-secrets in einem Wegwerf-Repository:
# weder die echte config/local-secrets.conf noch echte Container werden
# beruehrt. Werte von Secrets werden nie ausgegeben, nur Key-Namen und
# Dateieigenschaften geprueft.

# TLS-Material einmal je Datei erzeugen (RSA-Erzeugung ist teuer) und in
# Tests, die nicht die Erzeugung selbst pruefen, in die Sandbox kopieren.
setup_file() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
  export TMPDIR="${REPO_ROOT}/tmp"
  mkdir -p "${TMPDIR}"
  export TLS_FIXTURE="${TMPDIR}/stack-up-tls-fixture"
  local tls="${TLS_FIXTURE}/otlp-tls"
  local private="${TLS_FIXTURE}/otlp-tls-private"
  rm -rf "${TLS_FIXTURE}"
  mkdir -p "${tls}" "${private}"

  openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 30 \
    -keyout "${private}/ca.key" -out "${tls}/ca.crt" \
    -subj '/CN=calc-local-ca' \
    -addext 'basicConstraints=critical,CA:TRUE' \
    -addext 'keyUsage=critical,keyCertSign,cRLSign' >/dev/null 2>&1
  openssl req -newkey rsa:2048 -nodes -sha256 \
    -keyout "${tls}/server.key" -out "${tls}/server.csr" \
    -subj '/CN=otel-collector' >/dev/null 2>&1
  cat >"${tls}/server.ext" <<'EOF'
basicConstraints=CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:otel-collector,DNS:frontend,DNS:localhost,IP:127.0.0.1
EOF
  openssl x509 -req -sha256 -days 30 -in "${tls}/server.csr" \
    -CA "${tls}/ca.crt" -CAkey "${private}/ca.key" -CAcreateserial \
    -out "${tls}/server.crt" -extfile "${tls}/server.ext" >/dev/null 2>&1
  rm -f "${tls}/server.csr" "${tls}/server.ext" "${tls}"/*.srl
}

teardown_file() {
  rm -rf "${TLS_FIXTURE}"
}

setup() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
  export TMPDIR="${REPO_ROOT}/tmp"
  mkdir -p "${TMPDIR}"
}

# Kopiert gueltiges TLS-Material in die Sandbox, damit stack-up.sh es
# wiederverwendet statt neu zu erzeugen. Der Server-Schluessel wird bewusst auf
# 644 gesetzt, damit der chmod-600-Test die Rechte-Korrektur durch stack-up.sh
# tatsaechlich beobachtet.
_seed_tls() {
  local sandbox="$1"
  mkdir -p "${sandbox}/tmp/otlp-tls" "${sandbox}/tmp/otlp-tls-private"
  cp "${TLS_FIXTURE}/otlp-tls/ca.crt" "${sandbox}/tmp/otlp-tls/ca.crt"
  cp "${TLS_FIXTURE}/otlp-tls/server.crt" "${sandbox}/tmp/otlp-tls/server.crt"
  cp "${TLS_FIXTURE}/otlp-tls/server.key" "${sandbox}/tmp/otlp-tls/server.key"
  cp "${TLS_FIXTURE}/otlp-tls-private/ca.key" \
    "${sandbox}/tmp/otlp-tls-private/ca.key"
  chmod 644 "${sandbox}/tmp/otlp-tls/server.key"
}

# Wegwerf-Repository mit Kopie des Skripts und Stubs fuer die Kommandos, die
# sonst Container oder Netzwerk braeuchten.
_make_stack_sandbox() {
  local sandbox="$1"
  rm -rf "${sandbox}"
  mkdir -p "${sandbox}/scripts" "${sandbox}/bin"
  git init -q "${sandbox}"
  cp "${REPO_ROOT}/scripts/stack-up.sh" "${sandbox}/scripts/stack-up.sh"
  chmod +x "${sandbox}/scripts/stack-up.sh"
  printf 'services: {}\n' >"${sandbox}/podman-compose.yml"
  printf '#!/bin/sh\nexit 0\n' >"${sandbox}/bin/podman-compose"
  printf '#!/bin/sh\nexit 0\n' >"${sandbox}/bin/curl"
  printf '#!/bin/sh\nexit 0\n' >"${sandbox}/bin/podman"
  chmod +x "${sandbox}/bin/podman-compose" "${sandbox}/bin/curl" \
    "${sandbox}/bin/podman"
}

_run_stack_up() {
  local sandbox="$1"
  shift
  run env PATH="${sandbox}/bin:${PATH}" \
    bash "${sandbox}/scripts/stack-up.sh" "$@"
}

# Nur Dateien, die openssl als X.509-Zertifikat liest.
_cert_files() {
  local dir="$1" file
  for file in "${dir}"/*; do
    [ -f "${file}" ] || continue
    if openssl x509 -in "${file}" -noout 2>/dev/null; then
      printf '%s\n' "${file}"
    fi
  done
}

# Nur Dateien, die openssl als Schluesseldatei liest.
_key_files() {
  local dir="$1" file
  for file in "${dir}"/*; do
    [ -f "${file}" ] || continue
    if openssl pkey -in "${file}" -noout 2>/dev/null; then
      printf '%s\n' "${file}"
    fi
  done
}

@test "stack-up.sh --init-local-secrets ergaenzt OTLP- und Seed-User-Keys" {
  sandbox="${TMPDIR}/stack-up-keys"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  secrets="${sandbox}/config/local-secrets.conf"
  [ -f "${secrets}" ]
  [ "$(stat -c '%a' "${secrets}")" = "600" ]

  run grep -qE '^OTLP_CLIENT_ID=.+$' "${secrets}"
  [ "$status" -eq 0 ]

  run grep -qE '^OTLP_CLIENT_SECRET=[0-9a-f]{16,}$' "${secrets}"
  [ "$status" -eq 0 ]

  run grep -qE '^SEED_USER1_PASSWORD=[0-9a-f]{16,}$' "${secrets}"
  [ "$status" -eq 0 ]
}

@test "stack-up.sh --init-local-secrets laesst vorhandene Werte unveraendert und ergaenzt fehlende Keys" {
  sandbox="${TMPDIR}/stack-up-preserve"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"
  secrets="${sandbox}/config/local-secrets.conf"
  mkdir -p "${sandbox}/config"
  {
    printf 'LOOPBACK_BIND=%s\n' '127.0.0.1'
    printf 'WEBUI_PORT=%s\n' '8080'
    printf 'POSTGRES_USER=%s\n' 'calculator'
    printf 'POSTGRES_PASSWORD=%s\n' 'bleibt-unveraendert-1'
    printf 'POSTGRES_DB=%s\n' 'calculator'
    printf 'OTEL_MONITOR_USER=%s\n' 'otel_monitor'
    printf 'OTEL_MONITOR_PASSWORD=%s\n' 'bleibt-unveraendert-2'
    printf 'REDIS_PASSWORD=%s\n' 'bleibt-unveraendert-3'
  } >"${secrets}"
  chmod 600 "${secrets}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  run grep -qx 'POSTGRES_PASSWORD=bleibt-unveraendert-1' "${secrets}"
  [ "$status" -eq 0 ]
  run grep -qx 'OTEL_MONITOR_PASSWORD=bleibt-unveraendert-2' "${secrets}"
  [ "$status" -eq 0 ]
  run grep -qx 'REDIS_PASSWORD=bleibt-unveraendert-3' "${secrets}"
  [ "$status" -eq 0 ]

  run grep -qE '^OTLP_CLIENT_ID=.+$' "${secrets}"
  [ "$status" -eq 0 ]
  run grep -qE '^OTLP_CLIENT_SECRET=.+$' "${secrets}"
  [ "$status" -eq 0 ]
  run grep -qE '^SEED_USER1_PASSWORD=.+$' "${secrets}"
  [ "$status" -eq 0 ]
}

@test "stack-up.sh --init-local-secrets ist idempotent" {
  sandbox="${TMPDIR}/stack-up-idempotent"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"
  secrets="${sandbox}/config/local-secrets.conf"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]
  sort "${secrets}" >"${sandbox}/first.sorted"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]
  sort "${secrets}" >"${sandbox}/second.sorted"

  # Vergleich ueber sortierte Dateien: keine Werte im Testoutput.
  run cmp -s "${sandbox}/first.sorted" "${sandbox}/second.sorted"
  [ "$status" -eq 0 ]

  # Der zweite Lauf muss die ergaenzten Keys weiterhin enthalten.
  run grep -q '^OTLP_CLIENT_SECRET=' "${secrets}"
  [ "$status" -eq 0 ]
  run grep -q '^SEED_USER1_PASSWORD=' "${secrets}"
  [ "$status" -eq 0 ]
}

@test "stack-up.sh --init-local-secrets erzeugt CA- und Server-Zertifikate unter tmp/otlp-tls" {
  sandbox="${TMPDIR}/stack-up-certs"
  _make_stack_sandbox "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  tls_dir="${sandbox}/tmp/otlp-tls"
  [ -d "${tls_dir}" ]

  ca_found=0
  server_found=0
  while IFS= read -r cert; do
    [ -n "${cert}" ] || continue
    if openssl x509 -in "${cert}" -noout -text 2>/dev/null | grep -q 'CA:TRUE'; then
      ca_found=1
    fi
    if openssl x509 -in "${cert}" -noout -ext subjectAltName 2>/dev/null |
      grep -q 'DNS:otel-collector'; then
      server_found=1
    fi
  done <<<"$(_cert_files "${tls_dir}")"

  [ "${ca_found}" -eq 1 ]
  [ "${server_found}" -eq 1 ]
}

@test "Server-Zertifikat enthaelt alle geforderten SAN-Eintraege" {
  sandbox="${TMPDIR}/stack-up-san"
  _make_stack_sandbox "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  tls_dir="${sandbox}/tmp/otlp-tls"
  server_san=""
  while IFS= read -r cert; do
    [ -n "${cert}" ] || continue
    san="$(openssl x509 -in "${cert}" -noout -ext subjectAltName 2>/dev/null)"
    if [[ "${san}" == *"DNS:otel-collector"* ]]; then
      server_san="${san}"
    fi
  done <<<"$(_cert_files "${tls_dir}")"

  [ -n "${server_san}" ]
  [[ "${server_san}" == *"DNS:otel-collector"* ]]
  [[ "${server_san}" == *"DNS:frontend"* ]]
  [[ "${server_san}" == *"DNS:localhost"* ]]
  [[ "${server_san}" == *"IP Address:127.0.0.1"* ]]
}

@test "TLS-Schluesseldateien sind nicht weltlesbar (chmod 600)" {
  sandbox="${TMPDIR}/stack-up-key-modes"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  tls_dir="${sandbox}/tmp/otlp-tls"
  key_count=0
  while IFS= read -r key; do
    [ -n "${key}" ] || continue
    key_count=$((key_count + 1))
    [ "$(stat -c '%a' "${key}")" = "600" ]
  done <<<"$(_key_files "${tls_dir}")"

  [ "${key_count}" -ge 1 ]
}

@test "stack-up.sh --init-local-secrets legt Seed-Passwoerter fuer admin, user1 und user2 an" {
  sandbox="${TMPDIR}/stack-up-seed-users"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  secrets="${sandbox}/config/local-secrets.conf"
  for key in SEED_ADMIN_PASSWORD SEED_USER1_PASSWORD SEED_USER2_PASSWORD; do
    run grep -qE "^${key}=[0-9a-f]{16,}$" "${secrets}"
    [ "$status" -eq 0 ]
  done
}

@test "stack-up.sh --init-local-secrets laesst vorhandene Seed-Passwoerter unveraendert" {
  sandbox="${TMPDIR}/stack-up-seed-preserve"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"
  secrets="${sandbox}/config/local-secrets.conf"
  mkdir -p "${sandbox}/config"
  {
    printf 'LOOPBACK_BIND=%s\n' '127.0.0.1'
    printf 'WEBUI_PORT=%s\n' '8080'
    printf 'POSTGRES_USER=%s\n' 'calculator'
    printf 'POSTGRES_PASSWORD=%s\n' 'test-passwort-1'
    printf 'POSTGRES_DB=%s\n' 'calculator'
    printf 'OTEL_MONITOR_USER=%s\n' 'otel_monitor'
    printf 'OTEL_MONITOR_PASSWORD=%s\n' 'test-passwort-2'
    printf 'REDIS_PASSWORD=%s\n' 'test-passwort-3'
    printf 'SEED_ADMIN_PASSWORD=%s\n' 'behalten-admin'
    printf 'SEED_USER1_PASSWORD=%s\n' 'behalten-user1'
  } >"${secrets}"
  chmod 600 "${secrets}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  run grep -qx 'SEED_ADMIN_PASSWORD=behalten-admin' "${secrets}"
  [ "$status" -eq 0 ]
  run grep -qx 'SEED_USER1_PASSWORD=behalten-user1' "${secrets}"
  [ "$status" -eq 0 ]
  run grep -qE '^SEED_USER2_PASSWORD=[0-9a-f]{16,}$' "${secrets}"
  [ "$status" -eq 0 ]

  sort "${secrets}" >"${sandbox}/first.sorted"
  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]
  sort "${secrets}" >"${sandbox}/second.sorted"
  run cmp -s "${sandbox}/first.sorted" "${sandbox}/second.sorted"
  [ "$status" -eq 0 ]
}

@test "stack-up.sh bricht ab, wenn Pflicht-Keys fehlen, und nennt ihre Namen" {
  sandbox="${TMPDIR}/stack-up-required-keys"
  _make_stack_sandbox "${sandbox}"
  secrets="${sandbox}/config/local-secrets.conf"
  mkdir -p "${sandbox}/config"
  {
    printf 'LOOPBACK_BIND=%s\n' '127.0.0.1'
    printf 'WEBUI_PORT=%s\n' '8080'
    printf 'POSTGRES_USER=%s\n' 'calculator'
    printf 'POSTGRES_PASSWORD=%s\n' 'test-passwort-1'
    printf 'POSTGRES_DB=%s\n' 'calculator'
    printf 'OTEL_MONITOR_USER=%s\n' 'otel_monitor'
    printf 'OTEL_MONITOR_PASSWORD=%s\n' 'test-passwort-2'
    printf 'REDIS_PASSWORD=%s\n' 'test-passwort-3'
  } >"${secrets}"
  chmod 600 "${secrets}"

  _run_stack_up "${sandbox}" --timeout 1
  [ "$status" -ne 0 ]

  for key in OTLP_CLIENT_ID OTLP_CLIENT_SECRET SEED_USER1_PASSWORD \
    SEED_ADMIN_PASSWORD SEED_USER2_PASSWORD; do
    [[ "${output}" == *"${key}"* ]]
  done
}

@test "stack-up.sh erneuert bald ablaufende Server-Zertifikate, frische bleiben unveraendert" {
  sandbox="${TMPDIR}/stack-up-cert-renew"
  _make_stack_sandbox "${sandbox}"
  tls_dir="${sandbox}/tmp/otlp-tls"
  mkdir -p "${tls_dir}"

  openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 365 \
    -keyout "${tls_dir}/ca.key" -out "${tls_dir}/ca.crt" \
    -subj '/CN=calc-local-ca' >/dev/null 2>&1
  openssl req -newkey rsa:2048 -nodes -sha256 \
    -keyout "${tls_dir}/server.key" -out "${tls_dir}/server.csr" \
    -subj '/CN=otel-collector' >/dev/null 2>&1
  cat >"${tls_dir}/server.ext" <<'EOF'
subjectAltName=DNS:otel-collector,DNS:frontend,DNS:localhost,IP:127.0.0.1
EOF
  openssl x509 -req -sha256 -days 1 -in "${tls_dir}/server.csr" \
    -CA "${tls_dir}/ca.crt" -CAkey "${tls_dir}/ca.key" -CAcreateserial \
    -out "${tls_dir}/server.crt" -extfile "${tls_dir}/server.ext" \
    >/dev/null 2>&1
  rm -f "${tls_dir}/server.csr" "${tls_dir}/server.ext" "${tls_dir}"/*.srl

  # Vorbedingung: Das Zert laeuft in weniger als 1,5 Tagen ab.
  run openssl x509 -in "${tls_dir}/server.crt" -noout -checkend 129600
  [ "$status" -ne 0 ]
  before="$(sha256sum "${tls_dir}/server.crt" | cut -d' ' -f1)"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  after="$(sha256sum "${tls_dir}/server.crt" | cut -d' ' -f1)"
  [ "${before}" != "${after}" ]
  run openssl x509 -in "${tls_dir}/server.crt" -noout -checkend 129600
  [ "$status" -eq 0 ]

  # Ein frisches Zert bleibt beim naechsten Lauf unveraendert.
  fresh="$(sha256sum "${tls_dir}/server.crt" | cut -d' ' -f1)"
  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]
  [ "$(sha256sum "${tls_dir}/server.crt" | cut -d' ' -f1)" = "${fresh}" ]
}

@test "stack-up.sh uebergibt podman-compose einen absoluten OTLP_TLS_DIR aus der Sandbox" {
  sandbox="${TMPDIR}/stack-up-otlp-tls-dir"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"
  recorded="${sandbox}/otlp-tls-dir.txt"
  # Fake-Compose schreibt nur den exportierten Wert, startet nichts.
  cat >"${sandbox}/bin/podman-compose" <<EOF
#!/bin/sh
printf '%s' "\${OTLP_TLS_DIR:-}" >"${recorded}"
exit 0
EOF
  chmod +x "${sandbox}/bin/podman-compose"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  [ -f "${recorded}" ]
  otlp_tls_dir="$(cat "${recorded}")"
  [ -n "${otlp_tls_dir}" ]
  [[ "${otlp_tls_dir}" == /* ]]
  [ "${otlp_tls_dir}" = "${sandbox}/tmp/otlp-tls" ]
  [ "${otlp_tls_dir}" != "./tmp/otlp-tls" ]
}

@test "stack-up.sh --init-local-secrets schreibt WEBUI_PORT=8110 in die Vorlage" {
  sandbox="${TMPDIR}/stack-up-webui-port"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  secrets="${sandbox}/config/local-secrets.conf"
  run grep -qx 'WEBUI_PORT=8110' "${secrets}"
  [ "$status" -eq 0 ]
}

@test "stack-up.sh erzeugt selbstsigniertes WebUI-Zertifikat unter tmp/webui-tls" {
  sandbox="${TMPDIR}/stack-up-webui-tls"
  _make_stack_sandbox "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  tls_dir="${sandbox}/tmp/webui-tls"
  [ -f "${tls_dir}/server.crt" ]
  [ -f "${tls_dir}/server.key" ]

  run openssl x509 -in "${tls_dir}/server.crt" -noout
  [ "$status" -eq 0 ]

  san="$(openssl x509 -in "${tls_dir}/server.crt" -noout -ext subjectAltName 2>/dev/null)"
  [[ "${san}" == *"DNS:localhost"* ]]
  [[ "${san}" == *"IP Address:127.0.0.1"* ]]
}

@test "stack-up.sh uebergibt podman-compose einen absoluten WEBUI_TLS_DIR aus der Sandbox" {
  sandbox="${TMPDIR}/stack-up-webui-tls-dir"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"
  recorded="${sandbox}/webui-tls-dir.txt"
  # Fake-Compose schreibt nur den exportierten Wert, startet nichts.
  cat >"${sandbox}/bin/podman-compose" <<EOF
#!/bin/sh
printf '%s' "\${WEBUI_TLS_DIR:-}" >"${recorded}"
exit 0
EOF
  chmod +x "${sandbox}/bin/podman-compose"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  [ -f "${recorded}" ]
  webui_tls_dir="$(cat "${recorded}")"
  [ -n "${webui_tls_dir}" ]
  [[ "${webui_tls_dir}" == /* ]]
  [ "${webui_tls_dir}" = "${sandbox}/tmp/webui-tls" ]
}

@test "stack-up.sh prueft den WebUI-Health-Endpunkt per HTTPS ohne Zertifikatspruefung" {
  sandbox="${TMPDIR}/stack-up-webui-health"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"
  recorded="${sandbox}/curl-args.txt"
  cat >"${sandbox}/bin/curl" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >"${recorded}"
exit 0
EOF
  chmod +x "${sandbox}/bin/curl"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  [ -f "${recorded}" ]
  run grep -q 'https://localhost:' "${recorded}"
  [ "$status" -eq 0 ]
  run grep -qE '(^| )-k( |$)' "${recorded}"
  [ "$status" -eq 0 ]
}

@test "stack-up.sh --init-local-secrets ueberschreibt vorhandene TLS-Zertifikate nicht" {
  sandbox="${TMPDIR}/stack-up-cert-idempotent"
  _make_stack_sandbox "${sandbox}"
  _seed_tls "${sandbox}"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  tls_dir="${sandbox}/tmp/otlp-tls"
  server_cert=""
  while IFS= read -r cert; do
    [ -n "${cert}" ] || continue
    if openssl x509 -in "${cert}" -noout -ext subjectAltName 2>/dev/null |
      grep -q 'DNS:otel-collector'; then
      server_cert="${cert}"
    fi
  done <<<"$(_cert_files "${tls_dir}")"
  [ -n "${server_cert}" ]
  before="$(sha256sum "${server_cert}" | cut -d' ' -f1)"

  _run_stack_up "${sandbox}" --init-local-secrets --timeout 5
  [ "$status" -eq 0 ]

  after="$(sha256sum "${server_cert}" | cut -d' ' -f1)"
  [ "${before}" = "${after}" ]
}
