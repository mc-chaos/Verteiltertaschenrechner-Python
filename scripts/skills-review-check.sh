#!/bin/bash
# Linting: shellcheck scripts/skills-review-check.sh
# Formatting: shfmt -d scripts/skills-review-check.sh
# Testing: bash -n scripts/skills-review-check.sh; manuell
# Frameworks: jq (oder python3)
#
# Vergleicht skills-lock.json mit dem Review-Register docs/skills-review.md:
#   - Skill steht im Lockfile, aber nicht im Register
#   - Hash weicht ab (Register zeigt die ersten 12 Zeichen) -> neuer Review
#   - Status "abgelehnt" -> Warnung
#
# Ohne Register: nur ein Hinweis, Exit 0. Mit --strict werden Warnungen zu
# Exit 1; im Default bleibt der Exit 0.

set -euo pipefail

prefix="[skills-review]"
strict=0
warnings=0

usage() {
  cat << 'EOF'
Verwendung: scripts/skills-review-check.sh [--strict]

Vergleicht skills-lock.json mit docs/skills-review.md.

Optionen:
  -h, --help  Diese Hilfe anzeigen
  --strict    Warnungen fuehren zu Exit 1 (Default: Exit 0)
EOF
}

warn() {
  printf '%s WARN %s\n' "$prefix" "$*"
  warnings=$((warnings + 1))
}
info() { printf '%s INFO %s\n' "$prefix" "$*"; }
ok() { printf '%s OK %s\n' "$prefix" "$*"; }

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

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
if git rev-parse --git-dir > /dev/null 2>&1; then
  root="$(git rev-parse --show-toplevel)"
else
  root="$(cd "$script_dir/.." && pwd -P)"
fi

lock="$root/skills-lock.json"
register="$root/docs/skills-review.md"

# Ohne Register gibt es nichts zu vergleichen - bewusst Exit 0, auch mit
# --strict.
if [ ! -f "$register" ]; then
  info "kein Register $register - nichts zu pruefen"
  exit 0
fi

if [ ! -f "$lock" ]; then
  warn "skills-lock.json fehlt ($lock)"
  if [ "$strict" -eq 1 ]; then
    exit 1
  fi
  exit 0
fi

if ! command -v jq > /dev/null 2>&1 && ! command -v python3 > /dev/null 2>&1; then
  warn "weder jq noch python3 verfuegbar - Lockfile nicht lesbar"
  if [ "$strict" -eq 1 ]; then
    exit 1
  fi
  exit 0
fi

# Gibt "name<TAB>computedHash" je Skill aus (Hash kann leer sein).
lock_entries() {
  if command -v jq > /dev/null 2>&1; then
    jq -r '.skills // {} | to_entries[] | [.key, (.value.computedHash // "")] | @tsv' "$1"
  else
    python3 - "$1" << 'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    skills = json.load(handle).get("skills") or {}
for name, entry in skills.items():
    print(f"{name}\t{entry.get('computedHash') or ''}")
PY
  fi
}

# Gibt "name<TAB>hash<TAB>status" je Tabellenzeile des Registers aus.
register_entries() {
  awk -F'|' '
    /^\|[[:space:]]*`/ {
      name = $2
      hash = $5
      status = $6
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", name)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", hash)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", status)
      gsub(/`/, "", name)
      gsub(/`/, "", hash)
      printf "%s\t%s\t%s\n", name, hash, status
    }
  ' "$1"
}

declare -A reg_hash=()
declare -A reg_status=()
while IFS=$'\t' read -r name hash status; do
  [ -n "$name" ] || continue
  reg_hash["$name"]="$hash"
  reg_status["$name"]="$status"
done < <(register_entries "$register")

checked=0
missing=0
mismatched=0
rejected=0

while IFS=$'\t' read -r name lock_hash; do
  [ -n "$name" ] || continue
  checked=$((checked + 1))

  if [ -z "${reg_hash[$name]+x}" ]; then
    warn "Skill '$name' steht im Lockfile, aber nicht im Register"
    missing=$((missing + 1))
    continue
  fi

  if [ -n "$lock_hash" ]; then
    lock_prefix="${lock_hash:0:12}"
    register_hash="${reg_hash[$name]}"
    if [ "$register_hash" = "—" ] || [ -z "$register_hash" ]; then
      warn "Skill '$name': Register ohne Hash, Lockfile hat ${lock_prefix} - Review nachtragen"
      mismatched=$((mismatched + 1))
    elif [ "$register_hash" != "$lock_prefix" ]; then
      warn "Skill '$name': Hash abweichend (Register ${register_hash}, Lockfile ${lock_prefix}) - neuer Review noetig"
      mismatched=$((mismatched + 1))
    fi
  fi

  if [ "${reg_status[$name]}" = "abgelehnt" ]; then
    warn "Skill '$name' ist abgelehnt - nicht nutzen"
    rejected=$((rejected + 1))
  fi
done < <(lock_entries "$lock")

if [ "$warnings" -eq 0 ]; then
  ok "alle ${checked} Lockfile-Skills sind im Register konsistent"
else
  info "${checked} geprueft, ${missing} ohne Register, ${mismatched} mit abweichendem Hash, ${rejected} abgelehnt"
fi

if [ "$strict" -eq 1 ] && [ "$warnings" -gt 0 ]; then
  exit 1
fi
exit 0
