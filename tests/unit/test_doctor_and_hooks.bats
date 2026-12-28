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
  run bash -c 'printf "refs/heads/feature/TASK-99-test abc refs/heads/feature/TASK-99-test 000\n" | .githooks/hooks/pre-push/010-prevent-main-push origin file:///dev/null'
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

@test "scripts/backlog.sh wechselt in den Haupt-Checkout und reicht Argumente durch" {
  [ -x scripts/backlog.sh ]
  fakebin="${TMPDIR}/backlog-wrapper-bin"
  rm -rf "${fakebin}"
  mkdir -p "${fakebin}"
  cat > "${fakebin}/backlog" <<'EOF'
#!/bin/sh
printf '%s|%s\n' "$(pwd)" "$*"
EOF
  chmod +x "${fakebin}/backlog"
  main_root="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"

  run env PATH="${fakebin}:${PATH}" bash -c 'cd tmp && ../scripts/backlog.sh task list --plain 2>/dev/null'
  rm -rf "${fakebin}"

  [ "$status" -eq 0 ]
  [ "$output" = "${main_root}|task list --plain" ]
}
