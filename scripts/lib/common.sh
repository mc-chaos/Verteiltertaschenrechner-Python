# shellcheck shell=bash
# Linting: shellcheck scripts/lib/common.sh
# Testing: indirekt ueber bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: shellcheck, bats
#
# Gemeinsame Pfad-Aufloesung fuer die Einstiegsskripte unter scripts/. Sie
# ersetzt fuenf Kopien desselben Blocks: SCRIPT_DIR, GIT_ROOT, MAIN_ROOT und
# TMPDIR werden genau einmal bestimmt. MAIN_ROOT ist der Haupt-Checkout; alle
# Artefakte liegen unter dessen tmp/, weil der Pfad kurz genug fuer
# AF_UNIX-Sockets ist.
#
# Verwendung in einem Skript (genau einmal aufrufen):
#   SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
#   # shellcheck source=scripts/lib/common.sh
#   source "${SCRIPT_DIR}/lib/common.sh"
#   resolve_project_paths

resolve_project_paths() {
  SCRIPT_DIR="${SCRIPT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
  GIT_ROOT="${GIT_ROOT:-$(git -C "${SCRIPT_DIR}" rev-parse --show-toplevel)}"
  local common_dir
  common_dir="$(git -C "${GIT_ROOT}" rev-parse --git-common-dir)"
  case "${common_dir}" in
    /*) ;;
    *) common_dir="${GIT_ROOT}/${common_dir}" ;;
  esac
  MAIN_ROOT="$(cd "${common_dir}/.." && pwd -P)"
  readonly SCRIPT_DIR GIT_ROOT MAIN_ROOT
  export TMPDIR="${MAIN_ROOT}/tmp"
  export UV_CACHE_DIR="${TMPDIR}/uv-cache"
  mkdir -p "${TMPDIR}" "${UV_CACHE_DIR}"
}
