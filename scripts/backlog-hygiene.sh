#!/bin/bash
# Linting: shellcheck scripts/backlog-hygiene.sh
# Formatting: shfmt -d scripts/backlog-hygiene.sh
# Testing: bash -n scripts/backlog-hygiene.sh; manuell
# Frameworks: git, backlog, gh (optional)
#
# Kleiner Hygiene-Check fuer den Backlog:
#   A - offene Tasks mit Status "In Progress", die aelter als
#       BACKLOG_STALE_DAYS Tage sind (Default 7, mtime der Task-Datei).
#   B - offene Pull Requests, deren Task nicht "In Review" oder "Done" ist
#       (nur wenn gh installiert und angemeldet ist).
#   C - Tasks ohne Meilenstein-Zuordnung, insbesondere [epic]-Tasks.
#   D - mehr als ein Meilenstein mit Status "aktiv".
#   E - aktiver Meilenstein, aber kein [epic]-Task des Meilensteins traegt
#       den Marker "Planning-Gate: PASS" (Task-Text oder Kommentar).
#   F - [epic]-Tasks ohne Kind-Tasks (kein Task nennt sie als Parent).
#
# Exit 0 im Default, Exit 1 mit --strict bei Warnungen.

set -euo pipefail

prefix="[backlog-hygiene]"
stale_days="${BACKLOG_STALE_DAYS:-7}"
strict=0
warnings=0

usage() {
  cat << 'EOF'
Verwendung: scripts/backlog-hygiene.sh [--strict]

Prueft den Backlog auf veraltete "In Progress"-Tasks, offene Pull Requests
ohne passenden Task-Status, Tasks ohne Meilenstein und mehrere aktive
Meilensteine.

Optionen:
  -h, --help  Diese Hilfe anzeigen
  --strict    Warnungen fuehren zu Exit 1 (Default: Exit 0)

Umgebung:
  BACKLOG_STALE_DAYS  Grenze in Tagen fuer "In Progress"-Tasks (Default 7)
EOF
}

warn() {
  printf '%s WARN %s\n' "$prefix" "$*"
  warnings=$((warnings + 1))
}
info() { printf '%s INFO %s\n' "$prefix" "$*"; }
ok() { printf '%s OK %s\n' "$prefix" "$*"; }
skip() { printf '%s SKIP %s\n' "$prefix" "$*"; }

while [ "$#" -gt 0 ]; do
  case "$1" in
    -h | --help)
      usage
      exit 0
      ;;
    --strict) strict=1 ;;
    *)
      printf '%s unbekannte Option: %s\n' "$prefix" "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

case "$stale_days" in
  '' | *[!0-9]*)
    printf '%s BACKLOG_STALE_DAYS muss eine ganze Zahl sein: %s\n' "$prefix" "$stale_days" >&2
    exit 2
    ;;
esac

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
backlog_wrapper="$script_dir/backlog.sh"

# Wie scripts/backlog.sh: die Git-Wurzel des Haupt-Checkouts ist der Ort des
# Backlogs, auch wenn das Skript aus einem Worktree laeuft.
if git rev-parse --git-dir > /dev/null 2>&1; then
  common_dir="$(git rev-parse --path-format=absolute --git-common-dir 2> /dev/null || true)"
  if [ -n "$common_dir" ]; then
    root="$(dirname "$common_dir")"
  else
    root="$(cd "$script_dir/.." && pwd -P)"
  fi
else
  root="$(cd "$script_dir/.." && pwd -P)"
fi

if [ ! -d "$root/backlog" ]; then
  info "kein backlog/ in $root - Pre-Projekt-Ausnahme, nichts zu pruefen"
  exit 0
fi

tasks_dir="$root/backlog/tasks"

file_mtime() {
  stat -c %Y "$1" 2> /dev/null || stat -f %m "$1"
}

# Liest einen Wert aus dem YAML-Frontmatter einer Task-Datei (erste Sektion).
frontmatter_value() {
  local file="$1" key="$2" raw
  raw="$(awk -v key="$key" '
    NR == 1 && $0 != "---" { exit }
    NR == 1 { fm = 1; next }
    fm && $0 == "---" { exit }
    fm && index($0, key ":") == 1 {
      sub("^" key ":[[:space:]]*", "")
      print
      exit
    }
  ' "$file")"
  printf '%s' "$raw" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' | tr -d "\"'"
}

# Namen der aktiven Meilensteine aus `backlog milestone list --plain`.
active_milestone_names() {
  awk '
    /^Active milestones/ { active = 1; next }
    active && /^[[:space:]]*$/ { next }
    active && /^[^[:space:]]/ { active = 0 }
    active && /\([0-9]+\/[0-9]+ done\)/ {
      line = $0
      sub(/^[[:space:]]*[^:]+:[[:space:]]*/, "", line)
      sub(/[[:space:]]*\([0-9]+\/[0-9]+ done\).*$/, "", line)
      print line
    }
  '
}

# Wie active_milestone_names, liefert aber "ID<TAB>Name" je aktivem
# Meilenstein (z. B. "M1<TAB>Grundgeruest").
active_milestone_entries() {
  awk '
    /^Active milestones/ { active = 1; next }
    active && /^[[:space:]]*$/ { next }
    active && /^[^[:space:]]/ { active = 0 }
    active && /\([0-9]+\/[0-9]+ done\)/ {
      line = $0
      sub(/^[[:space:]]*/, "", line)
      id = line
      sub(/:.*/, "", id)
      name = line
      sub(/^[^:]+:[[:space:]]*/, "", name)
      sub(/[[:space:]]*\([0-9]+\/[0-9]+ done\).*$/, "", name)
      printf "%s\t%s\n", id, name
    }
  '
}

# 0 (wahr), wenn der Titel ein [epic]-Task markiert.
is_epic() {
  case "$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')" in
    \[epic\]*) return 0 ;;
  esac
  return 1
}

# ID eines Tasks: Frontmatter "id", sonst Dateiname vor " - ".
task_id_of() {
  local file="$1" id
  id="$(frontmatter_value "$file" id)"
  if [ -z "$id" ]; then
    id="$(basename "$file")"
    id="${id%% - *}"
  fi
  printf '%s' "$id" | tr '[:lower:]' '[:upper:]'
}

# Task-Prefix aus backlog/config.yml lesen (Default "task").
task_prefix="task"
if [ -f "$root/backlog/config.yml" ]; then
  configured_prefix="$(sed -nE 's/^task_prefix:[[:space:]]*"?([A-Za-z]+)"?[[:space:]]*$/\1/p' "$root/backlog/config.yml" | head -n1 || true)"
  if [ -n "$configured_prefix" ]; then
    task_prefix="$configured_prefix"
  fi
fi

# --- Pruefung A: veraltete "In Progress"-Tasks -------------------------
if [ ! -d "$tasks_dir" ]; then
  skip "kein backlog/tasks/ - Pruefung A uebersprungen"
elif [ ! -x "$backlog_wrapper" ]; then
  skip "scripts/backlog.sh nicht ausfuehrbar - Pruefung A uebersprungen"
else
  list_output="$("$backlog_wrapper" task list --plain --status "In Progress" 2> /dev/null || true)"
  in_progress_ids="$(printf '%s\n' "$list_output" | sed -nE 's/^[[:space:]]+([A-Za-z]+-[0-9]+(\.[0-9]+)?)[[:space:]]+-.*/\1/p')"
  if [ -z "$in_progress_ids" ]; then
    ok "keine offenen Tasks mit Status 'In Progress'"
  else
    now="$(date +%s)"
    found_stale=0
    while IFS= read -r task_id; do
      [ -n "$task_id" ] || continue
      lower_id="$(printf '%s' "$task_id" | tr '[:upper:]' '[:lower:]')"
      task_file="$(find "$tasks_dir" -maxdepth 1 -type f -iname "${lower_id} - *.md" -print -quit 2> /dev/null || true)"
      if [ -z "$task_file" ]; then
        warn "Task $task_id ist 'In Progress', aber keine Datei unter backlog/tasks/ gefunden"
        continue
      fi
      mtime="$(file_mtime "$task_file")"
      age_days=$(((now - mtime) / 86400))
      if [ "$age_days" -gt "$stale_days" ]; then
        warn "Task $task_id seit ${age_days} Tagen 'In Progress' (Grenze ${stale_days}): ${task_file#"$root/"}"
        found_stale=1
      fi
    done <<< "$in_progress_ids"
    if [ "$found_stale" -eq 0 ]; then
      ok "alle 'In Progress'-Tasks sind frischer als ${stale_days} Tage"
    fi
  fi
fi

# --- Pruefung B: offene PRs ohne passenden Task-Status -----------------
if ! command -v gh > /dev/null 2>&1; then
  skip "gh nicht installiert - Pruefung B (offene PRs) uebersprungen"
elif ! gh auth status > /dev/null 2>&1; then
  skip "gh nicht angemeldet - Pruefung B (offene PRs) uebersprungen"
elif [ ! -x "$backlog_wrapper" ]; then
  skip "scripts/backlog.sh nicht ausfuehrbar - Pruefung B uebersprungen"
else
  pr_list="$(gh pr list --json number,headRefName,title,url --jq '.[] | [.number, .headRefName, .title, .url] | @tsv' 2> /dev/null || true)"
  if [ -z "$pr_list" ]; then
    ok "keine offenen Pull Requests"
  else
    checked=0
    while IFS=$'\t' read -r pr_number branch _title url; do
      [ -n "$branch" ] || continue
      if [[ "$branch" =~ ^M[0-9]+(\.[0-9]+)?/task-([0-9]+(\.[0-9]+)?)(-|$) ]]; then
        task_id="$(printf '%s-%s' "$task_prefix" "${BASH_REMATCH[2]}" | tr '[:lower:]' '[:upper:]')"
      else
        info "PR #${pr_number}: Branch '${branch}' ohne Task-ID - uebersprungen"
        continue
      fi
      checked=$((checked + 1))
      status_raw="$("$backlog_wrapper" task view "$task_id" --plain 2> /dev/null | sed -nE 's/^Status:[[:space:]]*//p' | head -n1 || true)"
      status_text="$(printf '%s' "$status_raw" | sed -E 's/^[^[:alnum:]]+//')"
      status_lc="$(printf '%s' "$status_text" | tr '[:upper:]' '[:lower:]')"
      case "$status_lc" in
        "in review" | done) ;;
        *)
          if [ -z "$status_text" ]; then
            warn "PR #${pr_number} (${branch}) offen, Task ${task_id} nicht gefunden: ${url}"
          else
            warn "PR #${pr_number} (${branch}) offen, aber Task ${task_id} steht auf '${status_text}' statt 'In Review'/'Done': ${url}"
          fi
          ;;
      esac
    done <<< "$pr_list"
    if [ "$checked" -eq 0 ]; then
      ok "kein offener PR mit Task-ID im Branch"
    fi
  fi
fi

# --- Pruefung C: Meilenstein-Zuordnung ---------------------------------
if [ ! -d "$tasks_dir" ]; then
  skip "kein backlog/tasks/ - Pruefung C uebersprungen"
else
  unassigned=0
  while IFS= read -r task_file; do
    [ -n "$task_file" ] || continue
    milestone="$(frontmatter_value "$task_file" milestone)"
    if [ -n "$milestone" ]; then
      continue
    fi
    title="$(frontmatter_value "$task_file" title)"
    case "$title" in
      \[epic\]* | \[Epic\]* | \[EPIC\]*)
        warn "Epic ohne Meilenstein: ${task_file#"$root/"}"
        ;;
      *)
        warn "Task ohne Meilenstein-Zuordnung: ${task_file#"$root/"}"
        ;;
    esac
    unassigned=$((unassigned + 1))
  done < <(find "$tasks_dir" -maxdepth 1 -type f -name '*.md' | sort)
  if [ "$unassigned" -eq 0 ]; then
    ok "alle Tasks haben eine Meilenstein-Zuordnung"
  fi
fi

# --- Pruefung D: hoechstens ein aktiver Meilenstein ---------------------
if [ ! -x "$backlog_wrapper" ]; then
  skip "scripts/backlog.sh nicht ausfuehrbar - Pruefung D uebersprungen"
elif milestone_output="$("$backlog_wrapper" milestone list --plain 2> /dev/null)"; then
  if ! printf '%s\n' "$milestone_output" | grep -q '^Active milestones'; then
    skip "Meilenstein-Format unbekannt - Pruefung D uebersprungen"
  else
    active_names="$(printf '%s\n' "$milestone_output" | active_milestone_names)"
    active_count="$(printf '%s\n' "$active_names" | grep -c . || true)"
    if [ "$active_count" -gt 1 ]; then
      active_flat="$(printf '%s\n' "$active_names" | tr '\n' ' ')"
      warn "mehr als ein aktiver Meilenstein (${active_count}): ${active_flat% }"
    elif [ "$active_count" -eq 1 ]; then
      ok "genau ein aktiver Meilenstein: $(printf '%s' "$active_names")"
    else
      ok "kein aktiver Meilenstein"
    fi
  fi
else
  skip "Meilenstein-Abfrage fehlgeschlagen - Pruefung D uebersprungen"
fi

# --- Pruefung E: Planning-Gate-Marker im aktiven Meilenstein ----------
if [ ! -d "$tasks_dir" ]; then
  skip "kein backlog/tasks/ - Pruefung E uebersprungen"
elif [ ! -x "$backlog_wrapper" ]; then
  skip "scripts/backlog.sh nicht ausfuehrbar - Pruefung E uebersprungen"
elif e_output="$("$backlog_wrapper" milestone list --plain 2> /dev/null)" &&
  printf '%s\n' "$e_output" | grep -q '^Active milestones'; then
  active_entries="$(printf '%s\n' "$e_output" | active_milestone_entries)"
  active_total="$(printf '%s\n' "$active_entries" | grep -c . || true)"
  if [ "$active_total" -eq 0 ]; then
    ok "kein aktiver Meilenstein - Planning-Gate nicht erforderlich"
  else
    while IFS=$'\t' read -r m_id m_name; do
      [ -n "$m_id" ] || continue
      epic_count=0
      gate_ok=0
      while IFS= read -r task_file; do
        [ -n "$task_file" ] || continue
        title="$(frontmatter_value "$task_file" title)"
        is_epic "$title" || continue
        milestone="$(frontmatter_value "$task_file" milestone)"
        [ -n "$milestone" ] || continue
        if [ "$milestone" != "$m_id" ] && [ "$milestone" != "$m_name" ]; then
          continue
        fi
        epic_count=$((epic_count + 1))
        if grep -q 'Planning-Gate: PASS' "$task_file"; then
          gate_ok=1
        fi
      done < <(find "$tasks_dir" -maxdepth 1 -type f -name '*.md' | sort)
      if [ "$epic_count" -eq 0 ]; then
        warn "aktiver Meilenstein ${m_id} hat keinen [epic]-Task"
      elif [ "$gate_ok" -eq 0 ]; then
        warn "aktiver Meilenstein ${m_id}: kein [epic]-Task mit 'Planning-Gate: PASS'"
      else
        ok "Planning-Gate-Marker fuer aktiven Meilenstein ${m_id} vorhanden"
      fi
    done <<< "$active_entries"
  fi
else
  skip "Meilenstein-Abfrage fehlgeschlagen - Pruefung E uebersprungen"
fi

# --- Pruefung F: [epic]-Tasks ohne Kind-Tasks ---------------------------
if [ ! -d "$tasks_dir" ]; then
  skip "kein backlog/tasks/ - Pruefung F uebersprungen"
else
  declare -A has_children=()
  while IFS= read -r task_file; do
    [ -n "$task_file" ] || continue
    parent="$(frontmatter_value "$task_file" parent)"
    [ -n "$parent" ] || continue
    parent="$(printf '%s' "$parent" | tr '[:lower:]' '[:upper:]')"
    has_children["$parent"]=1
  done < <(find "$tasks_dir" -maxdepth 1 -type f -name '*.md' | sort)

  childless=0
  while IFS= read -r task_file; do
    [ -n "$task_file" ] || continue
    title="$(frontmatter_value "$task_file" title)"
    is_epic "$title" || continue
    epic_id="$(task_id_of "$task_file")"
    if [ -z "${has_children[$epic_id]:-}" ]; then
      warn "Epic ohne Kind-Tasks: ${task_file#"$root/"}"
      childless=$((childless + 1))
    fi
  done < <(find "$tasks_dir" -maxdepth 1 -type f -name '*.md' | sort)
  if [ "$childless" -eq 0 ]; then
    ok "alle [epic]-Tasks haben Kind-Tasks"
  fi
fi

# --- Ergebnis ----------------------------------------------------------
if [ "$warnings" -eq 0 ]; then
  ok "keine Auffaelligkeiten"
  exit 0
fi

info "$warnings Warnung(en)"
if [ "$strict" -eq 1 ]; then
  exit 1
fi
exit 0
