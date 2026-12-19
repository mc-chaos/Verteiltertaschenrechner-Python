#!/usr/bin/env bash
# Linting: shellcheck scripts/clean-tmp.sh
# Testing: bats tests/unit/test_clean_tmp.bats
# Frameworks: shellcheck, bats
#
# clean-tmp.sh — verwaisten Scratch-Inhalt sicher entfernen.
#
# Löscht Einträge in Scratch-Verzeichnissen, deren Änderungszeitpunkt älter
# als eine Schwelle ist. Standardmäßig wird NUR angezeigt (Dry-Run); gelöscht
# wird erst mit --apply.
#
# Aufruf (aus dem Projektwurzelverzeichnis):
#   scripts/clean-tmp.sh                      # Dry-Run auf die Standard-Ziele
#   scripts/clean-tmp.sh --apply              # Kandidaten wirklich löschen
#   scripts/clean-tmp.sh --dir <pfad> ...     # eigene Ziele statt der Standardliste
#   scripts/clean-tmp.sh --older-than <min>   # Altersschwelle in Minuten (Standard 60)
#
# Standard-Ziele:
#   <workspace>/tmp/
#   <workspace>/_tpl_Project/.tmp/
#   <workspace>/_tpl_Project/tmp/
#
# Sicherheitsregeln:
#   - nie das Zielverzeichnis selbst löschen, nur Einträge darin,
#   - nie außerhalb der Ziele etwas anfassen,
#   - nie mit Platzhalter löschen: erst die Kandidatenliste aufbauen und
#     ausgeben, dann per explizitem Pfad löschen,
#   - Dateien mit 'rm', Verzeichnisse mit 'rm -r' löschen,
#   - symbolische Links vollständig überspringen und als übersprungen melden,
#   - laufend benötigtes TLS-Material (otlp-tls/, otlp-tls-private/) und die
#     Pasta-Netzwerkkonfiguration (containers-pasta.conf) nie löschen,
#   - von git verfolgte Pfade nie löschen (Prüfung mit
#     'git ls-files --error-unmatch' von der Repo-Wurzel aus),
#   - git-Befehle nie in einen anderen Befehl weiterleiten (keine Pipes),
#   - .opencode/, .agents/, scripts/, worktrees/ und die Workspace-Wurzel
#     werden nie angetastet.

set -euo pipefail

die() {
  echo "FEHLER: $*" >&2
  exit 1
}

usage() {
  cat <<'EOF'
Aufruf (aus dem Projektwurzelverzeichnis):
  scripts/clean-tmp.sh                      # Dry-Run auf die Standard-Ziele
  scripts/clean-tmp.sh --apply              # Kandidaten wirklich löschen
  scripts/clean-tmp.sh --dir <pfad> ...     # eigene Ziele statt der Standardliste
  scripts/clean-tmp.sh --older-than <min>   # Altersschwelle in Minuten (Standard 60)
EOF
}

# Arbeitsverzeichnis des Skripts (auflösen, damit Symlinks nicht täuschen).
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
workspace="$(cd "$script_dir/.." && pwd -P)"

# Geschützte Verzeichnisse direkt unter der Workspace-Wurzel. Diese und die
# Workspace-Wurzel selbst sowie die Dateisystemwurzel werden nie angetastet.
protected_names=(.opencode .agents scripts worktrees)

# Einträge mit diesen Namen werden nie gelöscht: TLS-Zertifikatsmaterial und
# die Pasta-Netzwerkkonfiguration werden laufend gebraucht bzw. sind sensibel.
excluded_names=(otlp-tls otlp-tls-private containers-pasta.conf)

apply=0
older_minutes=60
dirs=()

while [ $# -gt 0 ]; do
  case "$1" in
    --dir)
      [ $# -ge 2 ] || die "Option --dir erwartet einen Pfad."
      dirs+=("$2")
      shift 2
      ;;
    --older-than)
      [ $# -ge 2 ] || die "Option --older-than erwartet eine Zahl (Minuten)."
      older_minutes="$2"
      shift 2
      ;;
    --apply)
      apply=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die "Unbekannte Option: $1. Erlaubt: --dir <pfad>, --older-than <min>, --apply."
      ;;
  esac
done

if ! [[ "$older_minutes" =~ ^[0-9]+$ ]]; then
  die "--older-than muss eine nicht-negative ganze Zahl sein: '$older_minutes'."
fi

# Ohne explizite Ziele gelten die drei Scratch-Verzeichnisse des Workspace.
if [ ${#dirs[@]} -eq 0 ]; then
  dirs=("$workspace/tmp" "$workspace/_tpl_Project/.tmp" "$workspace/_tpl_Project/tmp")
fi

# Macht einen Pfad absolut (ohne symbolische Links aufzulösen).
abs_path() {
  local p="$1"
  p="${p%/}"
  [ -n "$p" ] || p="/"
  case "$p" in
    /*) printf '%s\n' "$p" ;;
    *)  printf '%s/%s\n' "$PWD" "$p" ;;
  esac
}

# 0 (wahr), wenn der Zielpfad geschützt ist und nie angetastet werden darf.
is_protected() {
  local abs="$1" name p
  [ "$abs" = "/" ] && return 0
  [ "$abs" = "$workspace" ] && return 0
  for name in "${protected_names[@]}"; do
    p="$workspace/$name"
    if [ "$abs" = "$p" ] || [[ "$abs" == "$p"/* ]]; then
      return 0
    fi
  done
  return 1
}

# 0 (wahr), wenn <rel> (relativ zur Repo-Wurzel) von git verfolgt wird.
# ":(literal)" verhindert, dass Platzhalter-Zeichen in Dateinamen als
# Glob interpretiert werden; so wird eine verfolgte Datei nie übersehen.
is_tracked() {
  local root="$1" rel="$2"
  git -C "$root" ls-files --error-unmatch -- ':(literal)'"$rel" > /dev/null 2>&1
}

# Größe eines Eintrags in Bytes (Datei: stat; Verzeichnis: du, rekursiv).
entry_size() {
  local p="$1" line
  if [ -f "$p" ]; then
    stat -c %s -- "$p"
  else
    line="$(du -sb -- "$p" 2>/dev/null)"
    printf '%s\n' "${line%%$'\t'*}"
  fi
}

now="$(date +%s)"
cutoff=$(( now - older_minutes * 60 ))

candidates=()
total_size=0

# Für das Entfernen den Typ erst beim Löschen neu prüfen: Verzeichnisse mit
# 'rm -r', alles andere (Dateien) mit 'rm' — nie über einen symbolischen Link
# hinweg.
delete_one() {
  local p="$1"
  if [ -d "$p" ] && [ ! -L "$p" ]; then
    rm -r -- "$p"
  else
    rm -- "$p"
  fi
}

shopt -s nullglob dotglob

for target in "${dirs[@]}"; do
  target_abs="$(abs_path "$target")"

  # Symbolischer Link als Ziel wird nie verfolgt.
  if [ -L "$target_abs" ]; then
    continue
  fi
  # Nicht vorhanden oder kein Verzeichnis: still überspringen.
  if [ ! -d "$target_abs" ]; then
    continue
  fi

  target_abs="$(cd "$target_abs" && pwd -P)"
  if is_protected "$target_abs"; then
    die "Geschütztes Verzeichnis wird nicht angetastet: $target_abs"
  fi

  # Repo-Wurzel ermitteln, falls das Ziel in einem Git-Repository liegt.
  git_root=""
  if git_root="$(git -C "$target_abs" rev-parse --show-toplevel 2>/dev/null)"; then
    :
  else
    git_root=""
  fi

  for entry in "$target_abs"/*; do
    # Symbolische Links vollständig überspringen: nie verfolgen, nie das
    # Link-Ziel entfernen.
    if [ -L "$entry" ]; then
      echo "Übersprungen (symbolischer Link): $entry"
      continue
    fi

    if [ -f "$entry" ]; then
      typ="Datei"
    elif [ -d "$entry" ]; then
      typ="Verzeichnis"
    else
      echo "Übersprungen (sonstiger Typ): $entry"
      continue
    fi

    # Ausgenommene Namen (TLS-Material, Pasta-Konfiguration) nie anfassen.
    for excluded in "${excluded_names[@]}"; do
      if [ "${entry##*/}" = "$excluded" ]; then
        echo "Übersprungen (geschützt): $entry"
        continue 2
      fi
    done

    # Zu jung? Dann kein Kandidat.
    mtime="$(stat -c %Y -- "$entry")"
    if [ "$mtime" -ge "$cutoff" ]; then
      continue
    fi

    # Von git verfolgt? Dann nie löschen.
    if [ -n "$git_root" ] && [[ "$entry" == "$git_root"/* ]]; then
      rel="${entry#"$git_root"/}"
      if is_tracked "$git_root" "$rel"; then
        echo "Übersprungen (git-verfolgt): $entry"
        continue
      fi
    fi

    age_min=$(( (now - mtime) / 60 ))
    size="$(entry_size "$entry")"
    total_size=$(( total_size + size ))
    candidates+=("$entry")
    printf 'Kandidat: %s %s — %s B, %s Minuten alt\n' "$typ" "$entry" "$size" "$age_min"
  done
done

printf 'Zusammenfassung: %d Kandidat(en), %d B insgesamt.\n' "${#candidates[@]}" "$total_size"

if [ "$apply" -eq 1 ]; then
  failed=0
  deleted=0
  freed=0
  for entry in "${candidates[@]}"; do
    size="$(entry_size "$entry")"
    if [ -d "$entry" ] && [ ! -L "$entry" ]; then
      typ="Verzeichnis"
    else
      typ="Datei"
    fi
    if delete_one "$entry"; then
      deleted=$(( deleted + 1 ))
      freed=$(( freed + size ))
      printf 'Gelöscht (%s): %s\n' "$typ" "$entry"
    else
      failed=$(( failed + 1 ))
      echo "FEHLER: Löschen fehlgeschlagen: $entry" >&2
    fi
  done
  printf 'Zusammenfassung: %d gelöscht, %d B freigegeben, %d fehlgeschlagen.\n' \
    "$deleted" "$freed" "$failed"
  [ "$failed" -eq 0 ] || exit 1
fi
