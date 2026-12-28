# Linting: shellcheck tests/unit/test_doctor_and_hooks.bats
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats

setup() {
  GIT_ROOT="$(git rev-parse --show-toplevel)"
  export TMPDIR="${GIT_ROOT}/tmp"
  mkdir -p "${TMPDIR}"
}

teardown() {
  # Fehlschlag-Schutz (TASK-46): Hat ein Toggle-Test die Collector-Config
  # geaendert und bricht ab, stellt das Backup den Ausgangszustand wieder her.
  if [ -n "${TOGGLE_CONFIG_BACKUP:-}" ] && [ -f "${TOGGLE_CONFIG_BACKUP}" ]; then
    cp "${TOGGLE_CONFIG_BACKUP}" "$(git rev-parse --show-toplevel)/services/otel/otel-collector-config.yaml"
    rm -f "${TOGGLE_CONFIG_BACKUP}"
  fi
  # Fake-podman samt Log entfernen; keine Reste unter tmp/.
  if [ -n "${FAKE_PODMAN_DIR:-}" ]; then
    rm -rf "${FAKE_PODMAN_DIR}"
  fi
  # Wegwerf-Repo der protect-main-Tests entfernen, auch bei Fehlschlag (TASK-47).
  if [ -n "${PROTECT_MAIN_REPO:-}" ]; then
    rm -rf "${PROTECT_MAIN_REPO}"
  fi
}

@test "010-prevent-main-push blockiert Push auf refs/heads/main" {
  run bash -c 'printf "refs/heads/main abc refs/heads/main 000\n" | .githooks/hooks/pre-push/010-prevent-main-push origin file:///dev/null'
  [ "$status" -eq 1 ]
}

@test "010-prevent-main-push erlaubt Feature-Branch" {
  run bash -c 'printf "refs/heads/feature/test abc refs/heads/feature/test 000\n" | .githooks/hooks/pre-push/010-prevent-main-push origin file:///dev/null'
  [ "$status" -eq 0 ]
}

@test "doctor.sh meldet gesunde Projekt-Basis" {
  run scripts/doctor.sh
  [ "$status" -eq 0 ]
}

@test "ruff format --check . ist gruen" {
  run .venv/bin/ruff format --check .
  [ "$status" -eq 0 ]
}

@test "Secret-Scan blockiert echte Passwort-Zuweisungen, erlaubt Platzhalter" {
  hook="$(pwd)/.githooks/hooks/pre-commit/010-quality-checks"
  repo="${TMPDIR}/secret-scan-repo"
  rm -rf "${repo}"
  git init -q "${repo}"

  printf 'POSTGRES_PASSWORD=%s\n' "0123456789abcdef0123456789abcdef" > "${repo}/leaked.conf"
  git -C "${repo}" add leaked.conf
  run bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  [ "$status" -ne 0 ]

  git -C "${repo}" rm -q --cached leaked.conf
  printf 'POSTGRES_PASSWORD=<POSTGRES_PASSWORD>\n' > "${repo}/env-template"
  git -C "${repo}" add env-template
  run bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  [ "$status" -eq 0 ]
}

@test "uv cache dir liegt innerhalb des Projektrepositories" {
  MAIN_ROOT="$(cd "$(git rev-parse --git-common-dir)/.." && pwd -P)"
  unset UV_CACHE_DIR
  run uv cache dir
  [ "$status" -eq 0 ]
  cache_path="$(realpath -m "$output")"
  [[ "$cache_path" == "${MAIN_ROOT}"/* ]]
}

@test "otel-collector Config definiert filter/drop_healthz" {
  config="$(pwd)/services/otel/otel-collector-config.yaml"
  run grep -Eq '^  filter/drop_healthz:' "${config}"
  [ "$status" -eq 0 ]
}

@test "otel-collector traces-Pipeline bindet filter/drop_healthz ein" {
  config="$(pwd)/services/otel/otel-collector-config.yaml"
  run awk '
    /^    traces:$/ { in_traces = 1; next }
    in_traces && /^    [^ ]/ { in_traces = 0 }
    in_traces && /^      processors:$/ { in_proc = 1; next }
    in_proc && /^      [a-zA-Z_]/ { in_proc = 0 }
    in_proc && /^        - filter\/drop_healthz$/ { found = 1 }
    END { exit(found ? 0 : 1) }
  ' "${config}"
  [ "$status" -eq 0 ]
}

@test "otel-collector Config definiert unauthentifizierten otlp/nginx-Receiver auf 4320" {
  config="$(pwd)/services/otel/otel-collector-config.yaml"

  run awk '
    /^  otlp\/nginx:$/ { in_receiver = 1; next }
    in_receiver && /^  [^ ]/ { in_receiver = 0 }
    in_receiver && /^      grpc:$/ { in_grpc = 1; next }
    in_grpc && /^      [^ ]/ { in_grpc = 0 }
    in_grpc && /^        endpoint: 0\.0\.0\.0:4320$/ { found = 1 }
    END { exit(found ? 0 : 1) }
  ' "${config}"
  [ "$status" -eq 0 ]

  # Der Ausnahme-Eingang bleibt ohne auth/tls; Kommentarzeilen zaehlen nicht.
  run awk '
    /^  otlp\/nginx:$/ { in_receiver = 1; next }
    in_receiver && /^  [^ ]/ { in_receiver = 0 }
    in_receiver && !/^[[:space:]]*#/ && /(auth:|tls:|cert_file:|key_file:)/ { found = 1 }
    END { exit(found ? 1 : 0) }
  ' "${config}"
  [ "$status" -eq 0 ]
}

@test "otel-collector traces-Pipeline bindet otlp/nginx ein" {
  config="$(pwd)/services/otel/otel-collector-config.yaml"

  run awk '
    /^    traces:$/ { in_traces = 1; next }
    in_traces && /^    [^ ]/ { in_traces = 0 }
    in_traces && /^      receivers:$/ { in_recv = 1; next }
    in_recv && /^      [a-zA-Z_]/ { in_recv = 0 }
    in_recv && /^        - otlp\/nginx$/ { found = 1 }
    END { exit(found ? 0 : 1) }
  ' "${config}"
  [ "$status" -eq 0 ]

  # Nur Traces: genau ein Pipeline-Eintrag.
  run grep -Ec '^        - otlp/nginx$' "${config}"
  [ "$status" -eq 0 ]
  [ "$output" -eq 1 ]
}

@test "otel-collector Haupt- und pg-Eingang bleiben unveraendert" {
  config="$(pwd)/services/otel/otel-collector-config.yaml"

  run awk '
    /^  otlp:$/ { in_main = 1; next }
    in_main && /^  [^ ]/ { in_main = 0 }
    in_main && /^        endpoint: 0\.0\.0\.0:4317$/ { grpc = 1 }
    in_main && /^        endpoint: 0\.0\.0\.0:4318$/ { http = 1 }
    in_main && /authenticator: oidc/ { auth++ }
    in_main && /cert_file: \/certs\/server\.crt/ { cert++ }
    END { exit(grpc && http && auth == 2 && cert == 2 ? 0 : 1) }
  ' "${config}"
  [ "$status" -eq 0 ]

  run awk '
    /^  otlp\/pg:$/ { in_pg = 1; next }
    in_pg && /^  [^ ]/ { in_pg = 0 }
    in_pg && /^        endpoint: 0\.0\.0\.0:4319$/ { found = 1 }
    END { exit(found ? 0 : 1) }
  ' "${config}"
  [ "$status" -eq 0 ]
}

@test "otel-collector otlp/pg und otlp/nginx begrenzen die Anfragegroesse" {
  config="$(pwd)/services/otel/otel-collector-config.yaml"

  # otlp/pg ist OTLP/HTTP: max_request_body_size in Bytes, hoechstens das
  # Stack-Limit von 256 KiB (262144 Bytes) aus dem Frontend-Proxy.
  run awk '
    /^  otlp\/pg:$/ { in_r = 1; next }
    in_r && /^  [^ ]/ { in_r = 0 }
    in_r && /^[[:space:]]*#/ { next }
    in_r && /^[[:space:]]+max_request_body_size:[[:space:]]*[0-9]+$/ {
      v = $2; ok = (v > 0 && v <= 262144)
    }
    in_r && /^[[:space:]]+max_recv_msg_size_mib:[[:space:]]*[0-9]+$/ {
      v = $2; ok = (v > 0 && v <= 1)
    }
    END { exit(ok ? 0 : 1) }
  ' "${config}"
  [ "$status" -eq 0 ]

  # otlp/nginx ist OTLP/gRPC: max_recv_msg_size_mib in MiB, hoechstens 1 MiB.
  run awk '
    /^  otlp\/nginx:$/ { in_r = 1; next }
    in_r && /^  [^ ]/ { in_r = 0 }
    in_r && /^[[:space:]]*#/ { next }
    in_r && /^[[:space:]]+max_request_body_size:[[:space:]]*[0-9]+$/ {
      v = $2; ok = (v > 0 && v <= 262144)
    }
    in_r && /^[[:space:]]+max_recv_msg_size_mib:[[:space:]]*[0-9]+$/ {
      v = $2; ok = (v > 0 && v <= 1)
    }
    END { exit(ok ? 0 : 1) }
  ' "${config}"
  [ "$status" -eq 0 ]
}

@test "reload-otel-collector.sh --help zeigt Verwendung" {
  [ -x scripts/reload-otel-collector.sh ]
  run scripts/reload-otel-collector.sh --help
  [ "$status" -eq 0 ]
  [[ "$output" == *"Validiert services/otel"* ]]
}

@test "otel-collector Config definiert markierten otlphttp/otel_mcp-Exporter als Standard-off" {
  config="$(pwd)/services/otel/otel-collector-config.yaml"

  run grep -Fq '#Debugging otel-traces' "${config}"
  [ "$status" -eq 0 ]

  run grep -Eq '^  otlphttp/otel_mcp:$' "${config}"
  [ "$status" -eq 0 ]

  run grep -Fq 'endpoint: http://host.containers.internal:4319' "${config}"
  [ "$status" -eq 0 ]

  run grep -Eq '^    encoding: json$' "${config}"
  [ "$status" -eq 0 ]

  # Standardzustand: Toggle-Zeile ist auskommentiert.
  run grep -Eq '^[[:space:]]*# - otlphttp/otel_mcp  #Debugging otel-traces[[:space:]]*$' "${config}"
  [ "$status" -eq 0 ]

  run grep -Eq '^[[:space:]]*- otlphttp/otel_mcp  #Debugging otel-traces[[:space:]]*$' "${config}"
  [ "$status" -ne 0 ]

  run scripts/toggle-otel-debug.sh status
  [ "$status" -eq 0 ]
  [[ "$output" == *"off"* ]]
}

# Hermetischer podman-Ersatz (TASK-46): protokolliert jeden Aufruf in
# ${FAKE_PODMAN_LOG} und fasst keine echten Container an. `ps` liefert
# ${FAKE_PODMAN_CONTAINER} (leer = kein laufender Collector); exec, kill und
# alle sonstigen Aufrufe enden mit Exit 0.
_install_fake_podman() {
  FAKE_PODMAN_DIR="${TMPDIR}/fake-podman-${BATS_TEST_NUMBER}"
  rm -rf "${FAKE_PODMAN_DIR}"
  mkdir -p "${FAKE_PODMAN_DIR}/bin"
  FAKE_PODMAN_LOG="${FAKE_PODMAN_DIR}/calls.log"
  : > "${FAKE_PODMAN_LOG}"
  cat > "${FAKE_PODMAN_DIR}/bin/podman" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "${FAKE_PODMAN_LOG}"
case "$1" in
  ps)
    if [ -n "${FAKE_PODMAN_CONTAINER:-}" ]; then
      printf '%s\n' "${FAKE_PODMAN_CONTAINER}"
    fi
    ;;
esac
exit 0
EOF
  chmod +x "${FAKE_PODMAN_DIR}/bin/podman"
  export FAKE_PODMAN_DIR FAKE_PODMAN_LOG
}

@test "toggle-otel-debug.sh schaltet otel_mcp-Exporter sauber ein und aus" {
  [ -x scripts/toggle-otel-debug.sh ]
  config="$(pwd)/services/otel/otel-collector-config.yaml"
  before_hash="$(git hash-object "${config}")"
  run git diff --quiet -- "${config}"
  was_clean=$status

  # Hermetisch: Fake-podman ohne laufenden Container. Ein otel-collector auf
  # dem Host wuerde sonst einen Live-Reload ausloesen und den Test faerben
  # (TASK-46).
  _install_fake_podman
  export PATH="${FAKE_PODMAN_DIR}/bin:${PATH}"
  export FAKE_PODMAN_CONTAINER=""
  TOGGLE_CONFIG_BACKUP="${TMPDIR}/toggle-config-backup-${BATS_TEST_NUMBER}"
  cp "${config}" "${TOGGLE_CONFIG_BACKUP}"

  run scripts/toggle-otel-debug.sh on
  [ "$status" -eq 0 ]
  run scripts/toggle-otel-debug.sh status
  [ "$status" -eq 0 ]
  [[ "$output" == *"on"* ]]
  run grep -Eq '^[[:space:]]*- otlphttp/otel_mcp  #Debugging otel-traces[[:space:]]*$' "${config}"
  [ "$status" -eq 0 ]
  run yamllint "${config}"
  [ "$status" -eq 0 ]

  run scripts/toggle-otel-debug.sh off
  [ "$status" -eq 0 ]
  run scripts/toggle-otel-debug.sh status
  [ "$status" -eq 0 ]
  [[ "$output" == *"off"* ]]
  run grep -Eq '^[[:space:]]*# - otlphttp/otel_mcp  #Debugging otel-traces[[:space:]]*$' "${config}"
  [ "$status" -eq 0 ]
  [ "$(git hash-object "${config}")" = "${before_hash}" ]
  # Bei sauberem Arbeitsbaum (committeter Standardzustand) muss git diff leer sein.
  if [ "${was_clean}" -eq 0 ]; then
    run git diff --exit-code -- services/otel/otel-collector-config.yaml
    [ "$status" -eq 0 ]
  fi

  # Der Fake-podman wurde befragt (ps), aber kein exec/kill ausgeloest:
  # ohne laufenden Container gibt es keinen Live-Reload.
  [ -f "${FAKE_PODMAN_LOG}" ]
  run grep -Eq '^ps --filter name=otel-collector ' "${FAKE_PODMAN_LOG}"
  [ "$status" -eq 0 ]
  run grep -Eq '^(exec|kill)( |$)' "${FAKE_PODMAN_LOG}"
  [ "$status" -ne 0 ]

  rm -f "${TOGGLE_CONFIG_BACKUP}"
  TOGGLE_CONFIG_BACKUP=""
}

@test "toggle-otel-debug.sh laedt bei laufendem Collector live nach (exec vor kill)" {
  [ -x scripts/toggle-otel-debug.sh ]
  config="$(pwd)/services/otel/otel-collector-config.yaml"
  before_hash="$(git hash-object "${config}")"

  # Simulierter laufender Container: der Reload-Pfad muss gegen den Fake
  # laufen, nie gegen einen echten Host-Container (TASK-46).
  _install_fake_podman
  export PATH="${FAKE_PODMAN_DIR}/bin:${PATH}"
  export FAKE_PODMAN_CONTAINER="otel-collector-test"
  TOGGLE_CONFIG_BACKUP="${TMPDIR}/toggle-config-backup-${BATS_TEST_NUMBER}"
  cp "${config}" "${TOGGLE_CONFIG_BACKUP}"

  run scripts/toggle-otel-debug.sh on
  [ "$status" -eq 0 ]
  [[ "$output" == *"otel-collector laeuft (otel-collector-test)"* ]]

  # Reload-Pfad: ps -> exec (validate) -> kill (SIGHUP), alles am Fake.
  [ -f "${FAKE_PODMAN_LOG}" ]
  run grep -Fq 'ps --filter name=otel-collector --format {{.Names}}' "${FAKE_PODMAN_LOG}"
  [ "$status" -eq 0 ]
  run grep -Fq 'exec otel-collector-test /otelcol-contrib validate --config=/etc/otelcol-contrib/otel-collector-config.yaml' "${FAKE_PODMAN_LOG}"
  [ "$status" -eq 0 ]
  run grep -Fq 'kill --signal=HUP otel-collector-test' "${FAKE_PODMAN_LOG}"
  [ "$status" -eq 0 ]

  # Reihenfolge: validate (exec) strikt vor SIGHUP (kill).
  exec_line="$(grep -n '^exec ' "${FAKE_PODMAN_LOG}" | head -n 1 | cut -d: -f1)"
  kill_line="$(grep -n '^kill ' "${FAKE_PODMAN_LOG}" | head -n 1 | cut -d: -f1)"
  [ -n "${exec_line}" ]
  [ -n "${kill_line}" ]
  [ "${exec_line}" -lt "${kill_line}" ]

  # off stellt den Ausgangszustand wieder her (ebenfalls mit Reload-Pfad).
  run scripts/toggle-otel-debug.sh off
  [ "$status" -eq 0 ]
  run scripts/toggle-otel-debug.sh status
  [ "$status" -eq 0 ]
  [[ "$output" == *"off"* ]]
  run grep -Eq '^[[:space:]]*# - otlphttp/otel_mcp  #Debugging otel-traces[[:space:]]*$' "${config}"
  [ "$status" -eq 0 ]
  [ "$(git hash-object "${config}")" = "${before_hash}" ]

  rm -f "${TOGGLE_CONFIG_BACKUP}"
  TOGGLE_CONFIG_BACKUP=""
}

# Hermetisches Wegwerf-Repository mit gestagter, gueltiger pyproject.toml.
_make_toml_repo() {
  local repo="$1"
  rm -rf "${repo}"
  git init -q "${repo}"
  printf '[project]\nname = "hermetic"\nversion = "0.1.0"\n' > "${repo}/pyproject.toml"
  git -C "${repo}" add pyproject.toml
}

@test "Hook bricht ab, wenn taplo nicht auffindbar ist" {
  hook="$(pwd)/.githooks/hooks/pre-commit/010-quality-checks"
  base="${TMPDIR}/hook-taplo-missing"
  repo="${base}/repo"
  home="${base}/home"
  rm -rf "${base}"
  mkdir -p "${home}"
  _make_toml_repo "${repo}"

  run env -i HOME="${home}" PATH=/usr/bin:/bin bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  rm -rf "${base}"

  [ "$status" -ne 0 ]
  [[ "$output" == *taplo* ]]
}

@test "Hook loest taplo ueber HOME/.local/bin auf" {
  hook="$(pwd)/.githooks/hooks/pre-commit/010-quality-checks"
  base="${TMPDIR}/hook-taplo-local-bin"
  repo="${base}/repo"
  home="${base}/home"
  marker="${base}/taplo-called"
  rm -rf "${base}"
  mkdir -p "${home}/.local/bin"
  _make_toml_repo "${repo}"
  cat > "${home}/.local/bin/taplo" <<EOF
#!/bin/sh
printf 'called\n' > "${marker}"
exit 0
EOF
  chmod +x "${home}/.local/bin/taplo"

  run env -i HOME="${home}" PATH=/usr/bin:/bin bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  if [ -f "${marker}" ]; then
    taplo_called=1
  else
    taplo_called=0
  fi
  rm -rf "${base}"

  [ "$status" -eq 0 ]
  [ "${taplo_called}" -eq 1 ]
}

@test "Hook bricht ab, wenn das gefundene taplo fehlschlaegt" {
  hook="$(pwd)/.githooks/hooks/pre-commit/010-quality-checks"
  base="${TMPDIR}/hook-taplo-failing"
  repo="${base}/repo"
  home="${base}/home"
  rm -rf "${base}"
  mkdir -p "${home}/.local/bin"
  _make_toml_repo "${repo}"
  cat > "${home}/.local/bin/taplo" <<'EOF'
#!/bin/sh
exit 1
EOF
  chmod +x "${home}/.local/bin/taplo"

  run env -i HOME="${home}" PATH=/usr/bin:/bin bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  rm -rf "${base}"

  [ "$status" -ne 0 ]
  [[ "$output" == *taplo* ]]
}

@test "Hook loest taplo ueber HOME/.cargo/bin auf" {
  hook="$(pwd)/.githooks/hooks/pre-commit/010-quality-checks"
  base="${TMPDIR}/hook-taplo-cargo-bin"
  repo="${base}/repo"
  home="${base}/home"
  marker="${base}/taplo-called"
  rm -rf "${base}"
  mkdir -p "${home}/.cargo/bin"
  _make_toml_repo "${repo}"
  cat > "${home}/.cargo/bin/taplo" <<EOF
#!/bin/sh
printf 'called\n' > "${marker}"
exit 0
EOF
  chmod +x "${home}/.cargo/bin/taplo"

  run env -i HOME="${home}" PATH=/usr/bin:/bin bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  if [ -f "${marker}" ]; then
    taplo_called=1
  else
    taplo_called=0
  fi
  rm -rf "${base}"

  [ "$status" -eq 0 ]
  [ "${taplo_called}" -eq 1 ]
}

@test "doctor.sh findet taplo unter HOME/.local/bin" {
  doctor="$(pwd)/scripts/doctor.sh"
  base="${TMPDIR}/doctor-taplo-local-bin"
  repo="${base}/repo"
  home="${base}/home"
  rm -rf "${base}"
  mkdir -p "${home}/.local/bin"
  _make_toml_repo "${repo}"
  cat > "${home}/.local/bin/taplo" <<'EOF'
#!/bin/sh
exit 0
EOF
  chmod +x "${home}/.local/bin/taplo"

  run env -i HOME="${home}" PATH=/usr/bin:/bin bash -c 'cd "$1" && "$2"' _ "${repo}" "${doctor}"
  rm -rf "${base}"

  # doctor.sh darf in dieser Umgebung an anderer Stelle fehlschlagen; hier
  # zaehlt nur die Werkzeugmeldung zu taplo.
  [[ "$output" == *taplo* ]]
  [[ "$output" != *"taplo nicht gefunden"* ]]
}

@test "scripts/backlog.sh wechselt in die Git-Wurzel und reicht Argumente durch" {
  [ -x scripts/backlog.sh ]
  fakebin="${TMPDIR}/backlog-wrapper-bin"
  rm -rf "${fakebin}"
  mkdir -p "${fakebin}"
  cat > "${fakebin}/backlog" <<'EOF'
#!/bin/sh
printf '%s|%s\n' "$(pwd)" "$*"
EOF
  chmod +x "${fakebin}/backlog"

  run env PATH="${fakebin}:${PATH}" bash -c 'cd tmp && ../scripts/backlog.sh task list --plain'
  rm -rf "${fakebin}"

  [ "$status" -eq 0 ]
  [ "$output" = "$(git rev-parse --show-toplevel)|task list --plain" ]
}

# --- TASK-47: pre-commit-Hook 020-protect-main (RED, Implementierung folgt) ---

# Git-Aufrufe in Wegwerf-Repos mit fester Identitaet und explizitem hooksPath,
# damit globale Konfiguration (user.*, init.templateDir, core.hooksPath)
# die Faelle nicht verfaelscht.
_pm_git() {
  git -c user.name=Test -c user.email=test@example.invalid \
    -c core.hooksPath=.git/hooks "$@"
}

# Hermetisches Wegwerf-Repository auf main mit einem Initial-Commit.
# teardown() raeumt PROTECT_MAIN_REPO auch bei Fehlschlag ab.
_make_main_repo() {
  local repo="$1"
  rm -rf "${repo}"
  PROTECT_MAIN_REPO="${repo}"
  git init -q -b main "${repo}"
  printf 'basis\n' > "${repo}/basis.txt"
  _pm_git -C "${repo}" add basis.txt
  _pm_git -C "${repo}" commit -q -m init
}

@test "020-protect-main existiert und ist ausfuehrbar" {
  hook="$(pwd)/.githooks/hooks/pre-commit/020-protect-main"
  [ -f "${hook}" ]
  [ -x "${hook}" ]
}

@test "020-protect-main lehnt direkten Commit auf main ab" {
  hook="$(pwd)/.githooks/hooks/pre-commit/020-protect-main"
  # Vorbedingung: ohne ausfuehrbaren Hook waere die Ablehnung unten vacuous
  # (bash meldet 127 samt Pfad im Fehlertext).
  [ -x "${hook}" ]
  repo="${TMPDIR}/protect-main-deny"
  _make_main_repo "${repo}"

  run bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  [ "$status" -ne 0 ]
  [[ "$output" == *protect-main* || "$output" == *main* ]]
}

@test "020-protect-main erlaubt Feature-Branch" {
  hook="$(pwd)/.githooks/hooks/pre-commit/020-protect-main"
  [ -x "${hook}" ]
  repo="${TMPDIR}/protect-main-feature"
  _make_main_repo "${repo}"
  _pm_git -C "${repo}" checkout -q -b feature/TASK-99-test

  run bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  [ "$status" -eq 0 ]
}

@test "020-protect-main erlaubt Merge-Commit auf main (MERGE_HEAD)" {
  hook="$(pwd)/.githooks/hooks/pre-commit/020-protect-main"
  [ -x "${hook}" ]
  repo="${TMPDIR}/protect-main-merge"
  _make_main_repo "${repo}"
  _pm_git -C "${repo}" checkout -q -b feature/TASK-99-merge
  printf 'merge\n' > "${repo}/merge.txt"
  _pm_git -C "${repo}" add merge.txt
  _pm_git -C "${repo}" commit -q -m feature
  _pm_git -C "${repo}" checkout -q main
  _pm_git -C "${repo}" merge --no-commit --no-ff feature/TASK-99-merge

  # Echter Merge-Zustand: MERGE_HEAD existiert, noch kein Commit erzeugt.
  run git -C "${repo}" rev-parse -q --verify MERGE_HEAD
  [ "$status" -eq 0 ]

  run bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"
  [ "$status" -eq 0 ]
}

@test "020-protect-main blockiert main-Commit Ende-zu-Ende und erlaubt Feature-Commit" {
  hook="$(pwd)/.githooks/hooks/pre-commit/020-protect-main"
  [ -x "${hook}" ]
  repo="${TMPDIR}/protect-main-e2e"
  _make_main_repo "${repo}"
  mkdir -p "${repo}/.git/hooks"
  cp "${hook}" "${repo}/.git/hooks/pre-commit"
  chmod +x "${repo}/.git/hooks/pre-commit"
  printf 'direkt\n' > "${repo}/direkt.txt"
  _pm_git -C "${repo}" add direkt.txt

  # Direkter Commit auf main scheitert am installierten Hook (kein --no-verify).
  run _pm_git -C "${repo}" commit -m direct
  [ "$status" -ne 0 ]

  # Derselbe gestagte Inhalt auf dem Feature-Branch wird committet.
  _pm_git -C "${repo}" checkout -q -b feature/TASK-99-test
  run _pm_git -C "${repo}" commit -m feature
  [ "$status" -eq 0 ]
  run git -C "${repo}" log -1 --format=%s
  [ "$status" -eq 0 ]
  [ "$output" = "feature" ]
}

@test "020-protect-main veraendert auf main nichts (HEAD unveraendert)" {
  hook="$(pwd)/.githooks/hooks/pre-commit/020-protect-main"
  [ -x "${hook}" ]
  repo="${TMPDIR}/protect-main-readonly"
  _make_main_repo "${repo}"
  before="$(git -C "${repo}" rev-parse HEAD)"

  run bash -c 'cd "$1" && "$2"' _ "${repo}" "${hook}"

  # Der Hook prueft nur: kein neuer Commit, kein geaenderter Arbeitsbaum/Index.
  [ "$(git -C "${repo}" rev-parse HEAD)" = "${before}" ]
  run git -C "${repo}" status --porcelain
  [ "$status" -eq 0 ]
  [ -z "$output" ]
}
