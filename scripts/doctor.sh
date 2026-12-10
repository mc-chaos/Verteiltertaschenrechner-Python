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
export UV_CACHE_DIR="${GIT_ROOT}/tmp/uv-cache"
mkdir -p "${TMPDIR}" "${UV_CACHE_DIR}"

COMMON_DIR="$(git -C "${GIT_ROOT}" rev-parse --git-common-dir)"
case "${COMMON_DIR}" in
  /*) ;;
  *) COMMON_DIR="${GIT_ROOT}/${COMMON_DIR}" ;;
esac
MAIN_ROOT="$(cd "${COMMON_DIR}/.." && pwd -P)"

failures=0

section() { printf '\n== %s ==\n' "$*"; }
ok() { printf '  [OK]   %s\n' "$*"; }
warn() { printf '  [WARN] %s\n' "$*"; }
bad() {
  printf '  [FAIL] %s\n' "$*" >&2
  failures=$((failures + 1))
}

# Loest ein Werkzeug auf: erst PATH, dann ~/.local/bin, dann ~/.cargo/bin.
# Gibt den gefundenen Pfad aus; liefert 1, wenn nichts gefunden wurde.
resolve_tool() {
  local tool="$1"
  local home_dir="${HOME:-}"
  local candidate

  if candidate="$(command -v "${tool}" 2>/dev/null)"; then
    printf '%s\n' "${candidate}"
    return 0
  fi

  if [ -n "${home_dir}" ]; then
    for candidate in "${home_dir}/.local/bin/${tool}" "${home_dir}/.cargo/bin/${tool}"; do
      if [ -x "${candidate}" ]; then
        printf '%s\n' "${candidate}"
        return 0
      fi
    done
  fi

  return 1
}

section "Git & Projektwurzel"
if command -v git >/dev/null 2>&1 && git -C "${GIT_ROOT}" rev-parse --git-dir >/dev/null 2>&1; then
  ok "Git-Projektwurzel: ${GIT_ROOT}"
else
  bad "Git-Projektwurzel nicht gefunden."
fi

section "Python 3.12 (.venv)"
VENV_DIR=""
if [ -x "${GIT_ROOT}/.venv/bin/python" ]; then
  VENV_DIR="${GIT_ROOT}/.venv"
elif [ -x "${MAIN_ROOT}/.venv/bin/python" ]; then
  VENV_DIR="${MAIN_ROOT}/.venv"
fi
python_bin="${VENV_DIR}/bin/python"
if [ -n "${VENV_DIR}" ] && [ -x "${python_bin}" ]; then
  py_version="$("${python_bin}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || true)"
  if [ "${py_version}" = "3.12" ]; then
    ok "Interpreter: Python ${py_version} (${VENV_DIR})"
  else
    bad "Interpreter ist '${py_version}', erwartet wird 3.12."
  fi

  if "${python_bin}" -c 'import fastapi, uvicorn, pydantic, httpx, defusedxml, asyncpg, redis, opentelemetry.sdk' >/dev/null 2>&1; then
    ok "Kernabhaengigkeiten importierbar (fastapi, uvicorn, pydantic, httpx, defusedxml, asyncpg, redis, opentelemetry)."
  else
    bad "Mindestens eine Kernabhaengigkeit fehlt im .venv (uv sync ausfuehren)."
  fi
else
  bad ".venv fehlt oder ist nicht ausfuehrbar (geprueft: ${GIT_ROOT}/.venv und ${MAIN_ROOT}/.venv; uv venv + uv sync ausfuehren oder 'ln -s ../../.venv .venv' im Worktree anlegen)."
fi

section "Projektkonfiguration"
for file in pyproject.toml uv.lock uv.toml .gitignore .editorconfig config/env-template; do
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
  if tool_path="$(resolve_tool "${tool}")"; then
    ok "${tool} (${tool_path})"
  else
    case "${tool}" in
      shellcheck|taplo|yamllint)
        warn "${tool} nicht gefunden (gesucht in PATH, ~/.local/bin, ~/.cargo/bin; wird vom pre-commit-Hook verlangt)."
        ;;
      *)
        warn "${tool} nicht gefunden (nur fuer erweiterte Checks noetig)."
        ;;
    esac
  fi
done

printf '\n'
if [ "${failures}" -ne 0 ]; then
  printf 'doctor.sh: %s Problem(e) gefunden.\n' "${failures}" >&2
  exit 1
fi

printf 'doctor.sh: Projektbasis ist gesund.\n'
exit 0
