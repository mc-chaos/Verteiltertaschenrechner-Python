#!/usr/bin/env bash
# Linting: shellcheck scripts/lib/project-start-checks.sh
# Testing: bash -n scripts/lib/project-start-checks.sh
# Frameworks: bash, git, python3 (optional)
#
# Gemeinsame Prueflogik fuer den Projektstart. Wird von
# .githooks/hooks/pre-commit/070-project-start und scripts/doctor.sh gesourct.
# Die Bibliothek setzt kein set -e; der Aufrufer entscheidet.

PROJECT_START_MARKER_DIR="docs/projekt-start"

project_start_marker_keys() {
  printf '%s\n' \
    fragen runtime versionsmanager paketmanager testframework webui datenbank \
    schnittstellen deployment namenskonventionen abnahmekriterien lsp-runtime \
    mcp-runtime
}

_project_start_waiver_file() {
  # $1 repo_root, $2 key
  printf '%s' "$1/$PROJECT_START_MARKER_DIR/$2-entfaellt.ok"
}

_project_start_is_waived() {
  # $1 repo_root, $2 key
  local f
  f="$(_project_start_waiver_file "$1" "$2")"
  [ -f "$f" ] && [ -s "$f" ]
}

project_start_direct_checks() {
  # $1 repo_root. Gibt pro Punkt FEHLT/OK aus. Exit 0 wenn alles ok, sonst 1.
  local repo_root="$1"
  local rc=0
  local key

  # git-repo
  key="git-repo"
  if _project_start_is_waived "$repo_root" "$key"; then
    echo "OK $key (entfaellt: $PROJECT_START_MARKER_DIR/$key-entfaellt.ok)"
  elif git -C "$repo_root" rev-parse --git-dir > /dev/null 2>&1; then
    echo "OK $key"
  else
    echo "FEHLT $key Git-Repository nicht erkannt"
    rc=1
  fi

  # backlog
  key="backlog"
  if _project_start_is_waived "$repo_root" "$key"; then
    echo "OK $key (entfaellt: $PROJECT_START_MARKER_DIR/$key-entfaellt.ok)"
  elif [ -d "$repo_root/backlog" ]; then
    echo "OK $key"
  else
    echo "FEHLT $key Verzeichnis $repo_root/backlog fehlt"
    rc=1
  fi

  # milestone-m1
  key="milestone-m1"
  if _project_start_is_waived "$repo_root" "$key"; then
    echo "OK $key (entfaellt: $PROJECT_START_MARKER_DIR/$key-entfaellt.ok)"
  elif command -v backlog > /dev/null 2>&1; then
    if (cd "$repo_root" && backlog milestone list --plain 2> /dev/null | grep -q 'M1'); then
      echo "OK $key"
    else
      echo "FEHLT $key Milestone M1 nicht in 'backlog milestone list'"
      rc=1
    fi
  else
    echo "FEHLT $key backlog-CLI fehlt"
    rc=1
  fi

  # gh
  key="gh"
  if command -v gh > /dev/null 2>&1; then
    if gh auth status > /dev/null 2>&1; then
      echo "OK $key"
    else
      echo "FEHLT $key gh nicht angemeldet"
      rc=1
    fi
  else
    echo "FEHLT $key gh nicht installiert"
    rc=1
  fi

  # lsp-config
  key="lsp-config"
  if _project_start_is_waived "$repo_root" "$key"; then
    echo "OK $key (entfaellt: $PROJECT_START_MARKER_DIR/$key-entfaellt.ok)"
  else
    _lsp_ok=0
    if [ -f "$repo_root/opencode.jsonc" ]; then
      if command -v python3 > /dev/null 2>&1; then
        if python3 - "$repo_root/opencode.jsonc" << 'PY' > /dev/null 2>&1
import json, sys
src = open(sys.argv[1], encoding="utf-8").read()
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
data = json.loads("".join(out))
lsp = data.get("lsp", None)
raise SystemExit(0 if (lsp is True or isinstance(lsp, dict)) else 1)
PY
        then
          _lsp_ok=1
        fi
      elif grep -q '"lsp"' "$repo_root/opencode.jsonc"; then
        _lsp_ok=1
      fi
    fi
    if [ "$_lsp_ok" -eq 1 ]; then
      echo "OK $key"
    else
      if command -v python3 > /dev/null 2>&1; then
        echo "FEHLT $key opencode.jsonc enthaelt keinen gueltigen lsp-Schluessel"
      else
        echo "FEHLT $key opencode.jsonc enthaelt keinen lsp-Schluessel (Textpruefung, python3 fehlt)"
      fi
      rc=1
    fi
  fi

  # mcp-config
  key="mcp-config"
  if _project_start_is_waived "$repo_root" "$key"; then
    echo "OK $key (entfaellt: $PROJECT_START_MARKER_DIR/$key-entfaellt.ok)"
  else
    _mcp_ok=0
    if [ -f "$repo_root/opencode.jsonc" ]; then
      if command -v python3 > /dev/null 2>&1; then
        if python3 - "$repo_root/opencode.jsonc" << 'PY' > /dev/null 2>&1
import json, sys
src = open(sys.argv[1], encoding="utf-8").read()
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
data = json.loads("".join(out))
servers = data.get("mcp", {}).get("servers", None)
raise SystemExit(0 if (isinstance(servers, dict) and len(servers) > 0) else 1)
PY
        then
          _mcp_ok=1
        fi
      elif grep -q '"servers"' "$repo_root/opencode.jsonc"; then
        _mcp_ok=1
      fi
    fi
    if [ "$_mcp_ok" -eq 1 ]; then
      echo "OK $key"
    else
      if command -v python3 > /dev/null 2>&1; then
        echo "FEHLT $key opencode.jsonc enthaelt keinen nichtleeren .mcp.servers-Block"
      else
        echo "FEHLT $key opencode.jsonc enthaelt keinen .mcp.servers-Block (Textpruefung, python3 fehlt)"
      fi
      rc=1
    fi
  fi

  return "$rc"
}

project_start_marker_checks() {
  # $1 repo_root. Exit 1 wenn ein Marker fehlt.
  local repo_root="$1"
  local rc=0
  local key
  while IFS= read -r key; do
    [ -n "$key" ] || continue
    local f="$repo_root/$PROJECT_START_MARKER_DIR/$key.ok"
    if [ -f "$f" ] && [ -s "$f" ]; then
      echo "OK $key"
    else
      echo "FEHLT $key $PROJECT_START_MARKER_DIR/$key.ok"
      rc=1
    fi
  done < <(project_start_marker_keys)
  return "$rc"
}

project_start_hint() {
  echo "Siehe docs/project-start.md Abschnitt 1 (Startschuss und Fragekatalog)."
  echo "Nach Abschluss eines Punktes: Evidenz in docs/projekt-start/<key>.ok notieren (Datum, Prüfer, Nachweis)."
  echo "Ist ein Punkt für dieses Projekt nicht anwendbar (z. B. kein MCP-Server), Begruendung in docs/projekt-start/<key>-entfaellt.ok festhalten."
}
