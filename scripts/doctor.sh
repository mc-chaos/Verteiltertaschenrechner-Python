#!/usr/bin/env bash
# Linting: shellcheck scripts/doctor.sh
# Testing: bats tests/unit/test_doctor_and_hooks.bats
# Frameworks: bash, git, shellcheck, bats
#
# Prueft die lokale Projektbasis: Git-Wurzel, Python-3.12-.venv, Konfiguration,
# installierte Autohook-Wrapper, Backlog, Projektstart-Marker und Werkzeuge.

set -uo pipefail

oks=0
failures=0
warnings=0
skipped=0

ok() {
  printf '  [OK]   %s\n' "$1"
  oks=$((oks + 1))
}
na() {
  printf '  [N/A]  %s\n' "$1"
  skipped=$((skipped + 1))
}
warn() {
  printf '  [WARN] %s\n' "$1"
  warnings=$((warnings + 1))
}
fail() {
  printf '  [FAIL] %s\n' "$1" >&2
  failures=$((failures + 1))
}
section() { printf '\n== %s ==\n' "$1"; }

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

# Fuehrt ein beratendes Pruefskript aus und uebersetzt seine Zeilen
# "[prefix] WARN|OK|SKIP|INFO text" in die doctor-Zaehler. Der Exitcode des
# Skripts zaehlt nicht - diese Pruefungen sind Hinweise, keine Gates.
advisory() {
  local label="$1" script="$2" output line kind rest
  if [ ! -f "$script" ]; then
    na "$label: $script fehlt"
    return 0
  fi
  output="$(bash "$script" 2>&1 || true)"
  if [ -z "$output" ]; then
    na "$label: keine Ausgabe"
    return 0
  fi
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    if [[ "$line" =~ ^\[[^]]+\]\ (WARN|OK|SKIP|INFO)\ (.*)$ ]]; then
      kind="${BASH_REMATCH[1]}"
      rest="${BASH_REMATCH[2]}"
      case "$kind" in
        WARN) warn "$label: $rest" ;;
        OK) ok "$label: $rest" ;;
        SKIP | INFO) na "$label: $rest" ;;
      esac
    else
      warn "$label: $line"
    fi
  done <<< "$output"
}

repo_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -n "$repo_root" ]; then
  cd "$repo_root" || warn "Wechsel ins Repository-Root fehlgeschlagen"
else
  printf 'FEHLER: doctor.sh muss innerhalb eines Git-Repositories laufen.\n' >&2
  exit 1
fi

export TMPDIR="${repo_root}/tmp"
export UV_CACHE_DIR="${repo_root}/tmp/uv-cache"
mkdir -p "${TMPDIR}" "${UV_CACHE_DIR}"

# Haupt-Checkout ermitteln, damit Worktrees auf die kanonische Umgebung und
# Hook-Ablage des Haupt-Checkouts zurueckfallen koennen.
common_dir="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
MAIN_ROOT="$repo_root"
if [ -n "$common_dir" ]; then
  MAIN_ROOT="$(dirname "$common_dir")"
fi

section "Startprobe"
ok "Git-Repository (${repo_root})"

# Tatsaechlichen Hook-Pfad bestimmen: core.hooksPath hat Vorrang vor
# dem Standard <common-git-dir>/hooks.
hooks_path=""
configured_hooks="$(git config --get core.hooksPath 2>/dev/null || true)"
if [ -n "$configured_hooks" ]; then
  case "$configured_hooks" in
    /*) hooks_path="$configured_hooks" ;;
    *) hooks_path="${repo_root}/${configured_hooks}" ;;
  esac
  ok "core.hooksPath gesetzt (${configured_hooks})"
elif [ -n "$common_dir" ]; then
  hooks_path="${common_dir}/hooks"
fi

# Erwartete Hook-Typen aus den vorhandenen Verzeichnissen ableiten.
expected_hooks=()
if [ -d .githooks/hooks ]; then
  for hook_dir in .githooks/hooks/*/; do
    [ -d "$hook_dir" ] || continue
    expected_hooks+=("$(basename "$hook_dir")")
  done
else
  warn ".githooks/hooks/ fehlt"
fi

section "Hooks (Autohook)"
if [ -n "$hooks_path" ] && [ "${#expected_hooks[@]}" -gt 0 ]; then
  for hook in "${expected_hooks[@]}"; do
    hook_target="${hooks_path}/${hook}"
    if [ ! -e "$hook_target" ] && [ ! -L "$hook_target" ]; then
      fail "Hook ${hook} fehlt (bash .githooks/autohook.sh install)"
    elif [ ! -x "$hook_target" ]; then
      fail "Hook ${hook} ist nicht ausfuehrbar (bash .githooks/autohook.sh install)"
    elif ! grep -q "Autohook wrapper" "$hook_target" 2>/dev/null; then
      fail "Hook ${hook} ist kein Autohook-Wrapper (bash .githooks/autohook.sh install)"
    else
      ok "Hook ${hook} aktiv (Autohook-Wrapper)"
    fi
  done
elif [ "${#expected_hooks[@]}" -eq 0 ]; then
  warn "keine Hook-Typen unter .githooks/hooks/ gefunden"
fi

# Alle Hook-Skripte muessen ausfuehrbar sein.
if [ -d .githooks/hooks ]; then
  not_executable=0
  while IFS= read -r -d '' hook_script; do
    if [ ! -x "$hook_script" ]; then
      fail "Hook-Skript nicht ausfuehrbar: $hook_script"
      not_executable=1
    fi
  done < <(find .githooks/hooks -type f -print0)
  if [ "$not_executable" -eq 0 ]; then
    ok "alle Hook-Skripte ausfuehrbar"
  fi
fi
if [ -x ".githooks/autohook.sh" ]; then
  ok ".githooks/autohook.sh ist ausfuehrbar"
else
  fail ".githooks/autohook.sh ist nicht ausfuehrbar"
fi

section "Python 3.12 (.venv)"
VENV_DIR=""
if [ -x "${repo_root}/.venv/bin/python" ]; then
  VENV_DIR="${repo_root}/.venv"
elif [ -x "${MAIN_ROOT}/.venv/bin/python" ]; then
  VENV_DIR="${MAIN_ROOT}/.venv"
fi
if [ -n "$VENV_DIR" ]; then
  python_bin="${VENV_DIR}/bin/python"
  py_version="$("${python_bin}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || true)"
  if [ "$py_version" = "3.12" ]; then
    ok "Interpreter: Python ${py_version} (${VENV_DIR})"
  else
    fail "Interpreter ist '${py_version}', erwartet wird 3.12."
  fi

  if "${python_bin}" -c 'import fastapi, uvicorn, pydantic, httpx, asyncpg, redis, opentelemetry.sdk' >/dev/null 2>&1; then
    ok "Kernabhaengigkeiten importierbar (fastapi, uvicorn, pydantic, httpx, asyncpg, redis, opentelemetry)."
  else
    fail "Mindestens eine Kernabhaengigkeit fehlt im .venv (uv sync ausfuehren)."
  fi
else
  fail ".venv fehlt oder ist nicht ausfuehrbar (geprueft: ${repo_root}/.venv und ${MAIN_ROOT}/.venv; uv venv + uv sync ausfuehren oder 'ln -s ../../.venv .venv' im Worktree anlegen)."
fi

if [ -f pyproject.toml ] || [ -f uv.lock ]; then
  if command -v uv >/dev/null 2>&1; then
    ok "uv vorhanden ($(command -v uv))"
    if [ -f uv.lock ]; then
      if uv lock --check >/dev/null 2>&1; then
        ok "uv.lock konsistent"
      else
        fail "uv.lock passt nicht zu pyproject.toml"
      fi
    else
      warn "uv.lock fehlt"
    fi
  else
    warn "uv nicht installiert (pyproject.toml/uv.lock vorhanden)"
  fi
else
  na "uv: nicht anwendbar (kein pyproject.toml/uv.lock)"
fi

section "Projektkonfiguration"
for file in pyproject.toml uv.lock uv.toml .gitignore .editorconfig config/env-template podman-compose.yml; do
  if [ -f "${repo_root}/${file}" ]; then
    ok "${file}"
  else
    fail "${file} fehlt."
  fi
done

section "Versionsquelle"
version_source=""
if [ -f pyproject.toml ]; then
  version_source="pyproject.toml ([project].version)"
elif [ -f package.json ]; then
  version_source="package.json (.version)"
elif [ -f VERSION ]; then
  version_source="VERSION"
fi
if [ -n "$version_source" ]; then
  ok "Versionsquelle: ${version_source}"
else
  warn "keine Versionsquelle (pyproject.toml, package.json oder VERSION) - SemVer-Pflicht: eine Quelle anlegen"
fi

section "Branch-Muster"
if [ ! -d backlog ]; then
  na "Branch-Muster: backlog/ fehlt (Pre-Projekt)"
elif [ "${BRANCH_CHECK:-}" = "off" ]; then
  ok "Branch-Muster: BRANCH_CHECK=off"
else
  default_pattern='^(feature/TASK-[0-9]+(\.[0-9]+)?(-[a-z0-9-]+)?|release/[A-Za-z0-9._-]+|backlog/[0-9]{4}-[0-9]{2}-[0-9]{2})$'
  branch_pattern="${BRANCH_PATTERN:-$default_pattern}"
  current_branch="$(git symbolic-ref --short HEAD 2>/dev/null || true)"
  if [ -z "$current_branch" ]; then
    warn "Branch-Muster: aktueller Branch nicht ermittelbar (Detached HEAD?)"
  elif [ "$current_branch" = "main" ]; then
    na "Branch-Muster: '${current_branch}' ist geschuetzt und wird nicht geprueft"
  elif [[ "$current_branch" =~ $branch_pattern ]]; then
    ok "Branch-Muster: '${current_branch}' entspricht dem Muster"
  else
    warn "Branch-Muster: '${current_branch}' entspricht nicht '${branch_pattern}' (Overrides: BRANCH_PATTERN, BRANCH_CHECK=off)"
  fi
fi

section "Dateien"
if [ ! -f skills-lock.json ]; then
  warn "skills-lock.json fehlt"
elif command -v jq >/dev/null 2>&1; then
  if jq empty skills-lock.json >/dev/null 2>&1; then
    ok "skills-lock.json gueltig"
  else
    fail "skills-lock.json ungueltig"
  fi
elif command -v python3 >/dev/null 2>&1; then
  if python3 -m json.tool skills-lock.json >/dev/null 2>&1; then
    ok "skills-lock.json gueltig"
  else
    fail "skills-lock.json ungueltig"
  fi
else
  warn "skills-lock.json nicht pruefbar (jq und python3 fehlen)"
fi

if [ -f skills-lock.json ] && command -v jq >/dev/null 2>&1; then
  local_paths="$(jq -r '.skills // {} | to_entries[] | select(.value.skillPathScope == "project") | .value.skillPath' skills-lock.json 2>/dev/null || true)"
  if [ -z "$local_paths" ]; then
    na "skills-lock.json: keine lokalen Eintraege"
  else
    missing_paths=""
    while IFS= read -r skill_path; do
      [ -n "$skill_path" ] || continue
      [ -f "$skill_path" ] || missing_paths="${missing_paths}${missing_paths:+, }${skill_path}"
    done <<< "$local_paths"
    if [ -n "$missing_paths" ]; then
      warn "skills-lock.json: lokale Eintraege ohne Datei: ${missing_paths}"
    else
      ok "skills-lock.json: lokale Eintraege vorhanden"
    fi
  fi
fi

# Die Projektkonfiguration muss den Einschraenkungsblock fuer den Orchestrator
# enthalten: agents.orchestrator.permissions als nichtleeres Array.
if [ ! -f opencode.jsonc ]; then
  fail "opencode.jsonc fehlt"
elif command -v python3 >/dev/null 2>&1; then
  if python3 -c 'import json,sys
src = open("opencode.jsonc", encoding="utf-8").read()
out = []
i = 0
n = len(src)
in_str = False
while i < n:
    c = src[i]
    if in_str:
        out.append(c)
        if c == "\\" and i + 1 < n:
            out.append(src[i + 1])
            i += 2
            continue
        if c == "\"":
            in_str = False
        i += 1
        continue
    if c == "\"":
        in_str = True
        out.append(c)
        i += 1
        continue
    if c == "/" and i + 1 < n and src[i + 1] == "/":
        j = src.find("\n", i)
        if j < 0:
            break
        i = j
        continue
    if c == "/" and i + 1 < n and src[i + 1] == "*":
        j = src.find("*/", i + 2)
        if j < 0:
            break
        i = j + 2
        continue
    out.append(c)
    i += 1
perm = json.loads("".join(out)).get("agents", {}).get("orchestrator", {}).get("permissions")
sys.exit(0 if isinstance(perm, list) and len(perm) > 0 else 1)' >/dev/null 2>&1; then
    ok "opencode.jsonc: Einschraenkungsblock fuer den Orchestrator vorhanden"
  else
    fail "opencode.jsonc: agents.orchestrator.permissions fehlt oder ist kein nichtleeres Array"
  fi
elif grep -q '"orchestrator"' opencode.jsonc && grep -q '"permissions"' opencode.jsonc; then
  ok "opencode.jsonc: Einschraenkungsblock fuer den Orchestrator vorhanden (Textpruefung)"
else
  fail "opencode.jsonc: agents.orchestrator.permissions fehlt"
fi

worktree_count="$(git worktree list 2>/dev/null | wc -l)"
if [ "$worktree_count" -gt 1 ]; then
  ok "Worktrees: $((worktree_count - 1)) zusaetzlich"
else
  ok "keine zusaetzlichen Worktrees"
fi

if [ -d backlog ]; then
  task_count="$(find "${repo_root}/backlog/tasks" -maxdepth 1 -type f -name '*.md' 2>/dev/null | wc -l | tr -d ' ')"
  ok "backlog/ initialisiert (${task_count} Task-Dateien)."
else
  warn "Backlog nicht initialisiert (backlog init ausfuehren)."
fi

section "Werkzeuge"
for tool in shellcheck ruff pyright taplo yamllint bats podman podman-compose uv; do
  if tool_path="$(resolve_tool "${tool}")"; then
    ok "${tool} (${tool_path})"
  else
    warn "${tool} fehlt (gesucht in PATH, ~/.local/bin, ~/.cargo/bin)"
  fi
done

section "Skill-Review"
advisory "Skill-Review" scripts/skills-review-check.sh

section "Dokumentations-Links"
advisory "Dokumentation" scripts/check-docs.sh

section "Backlog in Worktrees"
worktree_paths=()
while IFS= read -r line; do
  case "$line" in
    "worktree "*) worktree_paths+=("${line#worktree }") ;;
  esac
done < <(git worktree list --porcelain 2>/dev/null || true)

found_dirty=0
for wt in "${worktree_paths[@]}"; do
  [ -d "$wt" ] || continue
  wt_git_dir="$(git -C "$wt" rev-parse --path-format=absolute --git-dir 2>/dev/null || true)"
  wt_common_dir="$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [ -n "$wt_git_dir" ] && [ -n "$wt_common_dir" ]; then
    wt_git_abs="$(cd "$wt_git_dir" && pwd -P)"
    wt_common_abs="$(cd "$wt_common_dir" && pwd -P)"
    if [ "$wt_git_abs" = "$wt_common_abs" ]; then
      continue
    fi
  fi
  dirty="$(git -C "$wt" status --porcelain -- backlog 2>/dev/null || true)"
  if [ -n "$dirty" ]; then
    warn "Backlog-Aenderungen im Worktree: ${wt} (nutze scripts/backlog.sh)"
    found_dirty=1
  fi
done
if [ "$found_dirty" -eq 0 ]; then
  na "keine Backlog-Aenderungen in verknuepften Worktrees"
fi

section "Backlog-Hygiene"
hygiene_script="scripts/backlog-hygiene.sh"
if [ ! -f "$hygiene_script" ]; then
  na "Backlog-Hygiene: $hygiene_script fehlt"
else
  hygiene_output="$(bash "$hygiene_script" 2>&1 || true)"
  if [ -z "$hygiene_output" ]; then
    na "Backlog-Hygiene: keine Ausgabe"
  else
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      case "$line" in
        "[backlog-hygiene] WARN "*)
          warn "Backlog-Hygiene: ${line#"[backlog-hygiene] WARN "}"
          ;;
        "[backlog-hygiene] OK "*)
          ok "Backlog-Hygiene: ${line#"[backlog-hygiene] OK "}"
          ;;
        "[backlog-hygiene] SKIP "*)
          na "Backlog-Hygiene: ${line#"[backlog-hygiene] SKIP "}"
          ;;
        "[backlog-hygiene] INFO "*)
          na "Backlog-Hygiene: ${line#"[backlog-hygiene] INFO "}"
          ;;
        *)
          warn "Backlog-Hygiene: $line"
          ;;
      esac
    done <<< "$hygiene_output"
  fi
fi

section "Projektstart"
lib_path="scripts/lib/project-start-checks.sh"
if [ -f "$lib_path" ]; then
  # shellcheck source=/dev/null
  . "$lib_path"
  if [ ! -d backlog ]; then
    na "Projektstart noch nicht begonnen (backlog/ fehlt)"
  else
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      case "$line" in
        "OK "*"(entfaellt:"*)
          na "Projektstart: $line"
          ;;
        "OK "*)
          ok "Projektstart: ${line#OK }"
          ;;
        "FEHLT "*)
          fail "Projektstart: ${line#FEHLT } (siehe docs/project-start.md)"
          ;;
        *)
          warn "Projektstart: $line"
          ;;
      esac
    done < <(project_start_direct_checks "$repo_root")
    while IFS= read -r line; do
      [ -n "$line" ] || continue
      case "$line" in
        "OK "*)
          ok "Projektstart: ${line#OK }"
          ;;
        "FEHLT "*)
          fail "Projektstart: ${line#FEHLT } (siehe docs/project-start.md)"
          ;;
        *)
          warn "Projektstart: $line"
          ;;
      esac
    done < <(project_start_marker_checks "$repo_root")
  fi
else
  warn "scripts/lib/project-start-checks.sh fehlt"
fi

printf '\n== Ergebnis: %s ok, %s Warnungen, %s Fehler, %s nicht anwendbar ==\n' \
  "$oks" "$warnings" "$failures" "$skipped"
if [ "$failures" -ne 0 ]; then
  printf 'doctor.sh: %s Problem(e) gefunden.\n' "$failures" >&2
  exit 1
fi
printf 'doctor.sh: Projektbasis ist gesund.\n'
exit 0
