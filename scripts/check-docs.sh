#!/bin/bash
# Linting: shellcheck scripts/check-docs.sh
# Formatting: shfmt -d scripts/check-docs.sh
# Testing: bash -n scripts/check-docs.sh; manuell
# Frameworks: git, awk, sed, grep, python3 (optional, fuer Anker)
#
# Prueft die Projektdokumentation:
#   1. jede docs/*.md (Top-Level, ausser index.md) ist in docs/index.md
#      verlinkt,
#   2. relative Markdown-Links in docs/**/*.md und README.md zeigen auf eine
#      existierende Zieldatei,
#   3. Anker datei.md#anker existieren als Ueberschrift in der Zieldatei
#      (GitHub-Slug: klein, Leerzeichen zu '-', Sonderzeichen entfernt).
#
# Externe URLs (http, https, mailto, ...) werden nicht angefasst - dafuer ist
# lychee im Hook zustaendig. Links in Code-Bloecken und Inline-Code werden
# ignoriert. Ohne python3 entfaellt die Ankerpruefung.
#
# Exit 0 im Default, Exit 1 mit --strict bei Befunden.

set -uo pipefail

prefix="[check-docs]"
strict=0
findings=0

usage() {
  cat << 'EOF'
Verwendung: scripts/check-docs.sh [--strict]

Prueft Index-Verlinkung, relative Links und Anker der Dokumentation.

Optionen:
  -h, --help  Diese Hilfe anzeigen
  --strict    Befunde fuehren zu Exit 1 (Default: Exit 0)
EOF
}

warn() {
  printf '%s WARN %s\n' "$prefix" "$*"
  findings=$((findings + 1))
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

# Inline-Links ](ziel) und Referenz-Definitionen [id]: ziel ausgeben.
# Fenced Code-Bloecke und Inline-Code werden vorher entfernt.
extract_links() {
  awk '
    /^[[:space:]]*(```|~~~)/ { fence = !fence; next }
    fence { next }
    {
      line = $0
      gsub(/`[^`]*`/, "", line)
      while (match(line, /\]\([^)]*\)/)) {
        print substr(line, RSTART + 2, RLENGTH - 3)
        line = substr(line, RSTART + RLENGTH)
      }
      if (match(line, /^[[:space:]]*\[[^]]+\]:[[:space:]]*[^[:space:]]+/)) {
        target = line
        sub(/^[[:space:]]*\[[^]]+\]:[[:space:]]*/, "", target)
        sub(/[[:space:]].*$/, "", target)
        print target
      }
    }
  ' "$1"
}

# 0, wenn der GitHub-Slug <anker> als Ueberschrift in <datei> vorkommt.
slug_exists() {
  local file="$1" anchor="$2"
  if ! command -v python3 > /dev/null 2>&1; then
    return 1
  fi
  python3 - "$file" "$anchor" << 'PY'
import re
import sys

path, wanted = sys.argv[1], sys.argv[2]
seen = {}
in_fence = False
with open(path, encoding="utf-8", errors="replace") as handle:
    for line in handle:
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if not match:
            continue
        slug = match.group(2).strip().lower()
        slug = re.sub(r"[^\w\- ]", "", slug)
        slug = slug.replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        candidate = slug if count == 0 else f"{slug}-{count}"
        if candidate == wanted:
            sys.exit(0)
sys.exit(1)
PY
}

index="$root/docs/index.md"
index_targets=()
if [ -f "$index" ]; then
  while IFS= read -r target; do
    file_part="${target%%#*}"
    [ -n "$file_part" ] || continue
    index_targets+=("$(basename "$file_part")")
  done < <(extract_links "$index")
else
  warn "docs/index.md fehlt"
fi

# --- Index-Verlinkung der Top-Level-Dokumente ---------------------------
if [ -f "$index" ] && [ -d "$root/docs" ]; then
  unlinked=0
  while IFS= read -r doc; do
    name="$(basename "$doc")"
    [ "$name" = "index.md" ] && continue
    linked=0
    for target in "${index_targets[@]}"; do
      if [ "$target" = "$name" ]; then
        linked=1
        break
      fi
    done
    if [ "$linked" -eq 0 ]; then
      warn "nicht in docs/index.md verlinkt: docs/$name"
      unlinked=$((unlinked + 1))
    fi
  done < <(find "$root/docs" -maxdepth 1 -type f -name '*.md' | sort)
  if [ "$unlinked" -eq 0 ]; then
    ok "alle Top-Level-Dokumente sind im Index verlinkt"
  fi
fi

# --- Relative Links und Anker ------------------------------------------
if command -v python3 > /dev/null 2>&1; then
  anchors_enabled=1
else
  anchors_enabled=0
  info "python3 fehlt - Anker werden nicht geprueft"
fi

checked_links=0
while IFS= read -r file; do
  [ -f "$file" ] || continue
  file_dir="$(dirname "$file")"
  while IFS= read -r target; do
    [ -n "$target" ] || continue
    case "$target" in
      http://* | https://* | ftp://* | mailto:* | tel:* | data:*) continue ;;
    esac

    target="${target#<}"
    target="${target%>}"
    target="${target%% *}"
    [ -n "$target" ] || continue

    case "$target" in
      \#*)
        target_file="$file"
        anchor="${target#\#}"
        ;;
      *)
        target_file_part="${target%%#*}"
        if [ "$target_file_part" = "$target" ]; then
          anchor=""
        else
          anchor="${target#*#}"
        fi
        target_file_part="${target_file_part//%20/ }"
        case "$target_file_part" in
          /*) target_file="$root$target_file_part" ;;
          *) target_file="$file_dir/$target_file_part" ;;
        esac
        ;;
    esac

    checked_links=$((checked_links + 1))

    if [ ! -e "$target_file" ]; then
      warn "Linkziel fehlt: ${file#"$root/"} -> $target"
      continue
    fi

    if [ -n "$anchor" ] && [ "$anchors_enabled" -eq 1 ] && [ -f "$target_file" ]; then
      if ! slug_exists "$target_file" "$anchor"; then
        warn "Anker fehlt: ${file#"$root/"} -> $target"
      fi
    fi
  done < <(extract_links "$file")
done < <(
  [ -f "$root/README.md" ] && printf '%s\n' "$root/README.md"
  [ -d "$root/docs" ] && find "$root/docs" -type f -name '*.md' | sort
)

if [ "$findings" -eq 0 ]; then
  ok "alle geprueften Links (${checked_links}) und Anker gueltig"
else
  info "${checked_links} Links geprueft, ${findings} Befund(e)"
fi

if [ "$strict" -eq 1 ] && [ "$findings" -gt 0 ]; then
  exit 1
fi
exit 0
