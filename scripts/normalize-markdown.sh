#!/usr/bin/env bash
# Linting: shellcheck scripts/normalize-markdown.sh
# Testing: bash -n scripts/normalize-markdown.sh; manuell
# Frameworks: bash
#
# Korrigiert die Einrueckung von Markdown-Dateien auf die Regel aus
# .editorconfig: Die fuehrenden Leerzeichen jeder Zeile muessen ein
# Vielfaches von indent_size sein. Der EditorConfig-Checker weist jede
# andere Zeile zurueck.
#
# Das Skript aendert ausschliesslich die Einrueckung und nur ausserhalb
# von Codebloecken. Inhalt in Codebloecken bleibt unangetastet, weil eine
# Verschiebung um ein Leerzeichen ASCII-Diagramme und Einrueckung im
# Codebeispiel zerstoeren wuerde. Der EditorConfig-Checker prueft
# Codebloecke trotzdem: Sie sind so zu schreiben, dass die fuehrenden
# Leerzeichen jeder Zeile gerade sind.
#
# Aufruf:  scripts/normalize-markdown.sh <pfad> [<pfad> ...]
#
# Ohne Argument werden alle versionierten Markdown-Dateien ausserhalb von
# .agents/ und backlog/ verarbeitet.
#
# Hintergrund: Agenten, die Voten oder Nachweise schreiben, ruecken
# Fortsetzungszeilen unter nummerierten Listen haeufig mit drei oder fuenf
# Leerzeichen ein. Bei indent_size = 2 ist das ein Gate-Befund. Statt jeden
# Agenten erneut zu erinnern, normalisiert dieses Skript vor dem Commit.

set -euo pipefail

if [ "${BASH_VERSINFO[0]:-0}" -lt 4 ]; then
  echo "[normalize-markdown] FEHLER: Bash 4 oder neuer wird benoetigt." >&2
  exit 1
fi

repo_root="$(git rev-parse --show-toplevel 2> /dev/null || pwd -P)"
cd "$repo_root"

targets=()
if [ "$#" -gt 0 ]; then
  for arg in "$@"; do
    if [ -d "$arg" ]; then
      while IFS= read -r -d '' file; do
        targets+=("$file")
      done < <(find "$arg" -type f -name '*.md' -print0)
    elif [ -f "$arg" ]; then
      targets+=("$arg")
    else
      echo "[normalize-markdown] FEHLER: $arg ist weder Datei noch Verzeichnis." >&2
      exit 1
    fi
  done
else
  while IFS= read -r -d '' file; do
    targets+=("$file")
  done < <(
    git ls-files -z -- '*.md' |
      grep -zv '^\.agents/' |
      grep -zv '^backlog/' ||
      true
  )
fi

if [ "${#targets[@]}" -eq 0 ]; then
  echo "[normalize-markdown] Keine Markdown-Dateien zu verarbeiten."
  exit 0
fi

changed_files=0
changed_lines=0

for file in "${targets[@]}"; do
  [ -f "$file" ] || continue
  result="$(
    python3 - "$file" << 'PY'
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
try:
    original = path.read_text(encoding="utf-8")
except (OSError, UnicodeDecodeError):
    print("0 0")
    sys.exit(0)

lines = original.split("\n")
out = []
in_fence = False
changed = 0

for line in lines:
    stripped = line.lstrip(" ")
    if stripped.startswith("```"):
        in_fence = not in_fence
        out.append(line)
        continue
    if not in_fence and stripped:
        indent = len(line) - len(stripped)
        if indent % 2 == 1:
            line = " " * (indent + 1) + stripped
            changed += 1
    out.append(line)

if changed:
    path.write_text("\n".join(out), encoding="utf-8")

print(f"{changed} {1 if changed else 0}")
PY
  )"
  lines="${result%% *}"
  files="${result##* }"
  if [ "$files" = "1" ]; then
    changed_files=$((changed_files + 1))
    changed_lines=$((changed_lines + lines))
    echo "[normalize-markdown] $file: $lines Zeilen angepasst"
  fi
done

echo "[normalize-markdown] Ergebnis: ${changed_files} Datei(en), ${changed_lines} Zeile(n) angepasst."
exit 0
