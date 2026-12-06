#!/usr/bin/env bash
# Linting: shellcheck scripts/doctor.sh
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats
#
# Prueft die lokale Projektbasis: Git-Wurzel, Python-3.12-.venv, Konfiguration,
# installierte Hooks, Backlog-Initialisierung und verfuegbare Werkzeuge.
set -euo pipefail

GIT_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "${GIT_ROOT}" ]; then
  printf 'FEHLER: doctor.sh muss innerhalb eines Git-Repositories laufen.\n' >&2
  exit 1
fi

export TMPDIR="${GIT_ROOT}/tmp"
mkdir -p "${TMPDIR}"

failures=0

section() { printf '\n== %s ==\n' "$*"; }
ok() { printf '  [OK]   %s\n' "$*"; }
warn() { printf '  [WARN] %s\n' "$*"; }
bad() {
  printf '  [FAIL] %s\n' "$*" >&2
  failures=$((failures + 1))
}

section "Git & Projektwurzel"
if command -v git >/dev/null 2>&1 && git -C "${GIT_ROOT}" rev-parse --git-dir >/dev/null 2>&1; then
  ok "Git-Projektwurzel: ${GIT_ROOT}"
else
  bad "Git-Projektwurzel nicht gefunden."
fi

section "Python 3.12 (.venv)"
python_bin="${GIT_ROOT}/.venv/bin/python"
if [ -x "${python_bin}" ]; then
  py_version="$("${python_bin}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || true)"
  if [ "${py_version}" = "3.12" ]; then
    ok "Interpreter: Python ${py_version}"
  else
    bad "Interpreter ist '${py_version}', erwartet wird 3.12."
  fi

  if "${python_bin}" -c 'import fastapi, uvicorn, pydantic, httpx, defusedxml, asyncpg, redis, opentelemetry.sdk' >/dev/null 2>&1; then
    ok "Kernabhaengigkeiten importierbar (fastapi, uvicorn, pydantic, httpx, defusedxml, asyncpg, redis, opentelemetry)."
  else
    bad "Mindestens eine Kernabhaengigkeit fehlt im .venv (uv sync ausfuehren)."
  fi
else
  bad ".venv fehlt oder ist nicht ausfuehrbar (uv venv + uv sync ausfuehren)."
fi

section "Projektkonfiguration"
for file in pyproject.toml uv.lock .gitignore .editorconfig config/env-template; do
  if [ -f "${GIT_ROOT}/${file}" ]; then
    ok "${file}"
  else
    bad "${file} fehlt."
  fi
done

section "Git-Hooks (Autohook)"
common_dir="$(git rev-parse --git-common-dir)"
case "${common_dir}" in
  /*) hooks_dir="${common_dir}/hooks" ;;
  *) hooks_dir="${GIT_ROOT}/${common_dir}/hooks" ;;
esac
for hook in pre-push commit-msg pre-commit; do
  if [ -x "${hooks_dir}/${hook}" ]; then
    ok "Hook aktiv: ${hook}"
  else
    bad "Hook fehlt: ${hook} (bash .githooks/autohook.sh install)."
  fi
done
if [ -x "${GIT_ROOT}/.githooks/autohook.sh" ]; then
  ok ".githooks/autohook.sh ist ausfuehrbar."
else
  bad ".githooks/autohook.sh ist nicht ausfuehrbar."
fi

section "Backlog"
if [ -d "${GIT_ROOT}/backlog" ]; then
  task_count="$(find "${GIT_ROOT}/backlog/tasks" -maxdepth 1 -type f -name '*.md' 2>/dev/null | wc -l | tr -d ' ')"
  ok "backlog/ initialisiert (${task_count} Task-Dateien)."
else
  bad "backlog/ fehlt (backlog init ausfuehren)."
fi

section "Werkzeuge (optional)"
for tool in shellcheck ruff pyright taplo yamllint bats podman podman-compose; do
  if command -v "${tool}" >/dev/null 2>&1; then
    ok "${tool}"
  else
    warn "${tool} nicht gefunden (nur fuer erweiterte Checks noetig)."
  fi
done

printf '\n'
if [ "${failures}" -ne 0 ]; then
  printf 'doctor.sh: %s Problem(e) gefunden.\n' "${failures}" >&2
  exit 1
fi

printf 'doctor.sh: Projektbasis ist gesund.\n'
exit 0
