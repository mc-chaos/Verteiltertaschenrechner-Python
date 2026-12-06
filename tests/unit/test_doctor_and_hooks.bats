# Linting: shellcheck tests/unit/test_doctor_and_hooks.bats
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats

setup() {
  GIT_ROOT="$(git rev-parse --show-toplevel)"
  export TMPDIR="${GIT_ROOT}/tmp"
  mkdir -p "${TMPDIR}"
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

@test "reload-otel-collector.sh --help zeigt Verwendung" {
  [ -x scripts/reload-otel-collector.sh ]
  run scripts/reload-otel-collector.sh --help
  [ "$status" -eq 0 ]
  [[ "$output" == *"Validiert services/otel"* ]]
}
