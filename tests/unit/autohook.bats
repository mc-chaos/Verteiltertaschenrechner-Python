#!/usr/bin/env bats
# Tests für den Hook-Dispatcher .githooks/autohook.sh.
#
# Der Dispatcher wird wie von Git aufgerufen: `autohook.sh install` legt
# Wrapper-Hooks unter .git/hooks/<typ> an, die den Dispatcher mit dem
# Hook-Typ als Argument aufrufen. Als Hook-Typ dient `pre-push`.
# Es werden ausschließlich Stub-Hooks ausgeführt.
#
# Alle Temporärpfade liegen unter <worktree>/tmp/ (gitignored); TMPDIR
# zeigt dorthin, nicht auf den Systemstandard. Aufräumen erfolgt in
# teardown per `find -depth -delete` (rm ist für diese Lane gesperrt).

setup() {
  WT_ROOT="$(cd "$BATS_TEST_DIRNAME/../.." && pwd -P)"
  AUTOHOOK_SRC="$WT_ROOT/.githooks/autohook.sh"
  if [ ! -f "$AUTOHOOK_SRC" ]; then
    # Kein `fail`: bats-core ohne bats-assert stellt es nicht bereit.
    printf 'autohook.sh nicht gefunden: %s\n' "$AUTOHOOK_SRC" >&2
    return 1
  fi

  SCRATCH="$WT_ROOT/tmp/autohook-bats.$BATS_TEST_NUMBER"
  # Reste eines abgebrochenen früheren Laufs entfernen, damit Marker
  # nicht aus einem alten Lauf stammen können.
  if [ -d "$SCRATCH" ]; then
    find "$SCRATCH" -depth -delete
  fi
  TEST_REPO="$SCRATCH/repo"
  mkdir -p "$SCRATCH/tmpdir"
  export TMPDIR="$SCRATCH/tmpdir"

  # --template= unterdrückt globale Hook-Templates: keine echten Hooks
  # im Test-Repository.
  git init -q --template= "$TEST_REPO"
  # Leeres Template: git legt dann auch .git/hooks nicht selbst an.
  mkdir -p "$TEST_REPO/.git/hooks"
  mkdir -p "$TEST_REPO/.githooks/hooks/pre-push"
  cat "$AUTOHOOK_SRC" >"$TEST_REPO/.githooks/autohook.sh"
  chmod +x "$TEST_REPO/.githooks/autohook.sh"
}

teardown() {
  if [ -n "${SCRATCH:-}" ] && [ -d "$SCRATCH" ]; then
    find "$SCRATCH" -depth -delete
  fi
}

# Stub-Hook erzeugen: schreibt seinen Namen in die Reihenfolge-Datei und
# endet mit dem gewünschten Exit-Code. Der Eintrag beweist, dass der
# Dispatcher den Hook wirklich ausgeführt hat (sonst wäre Exit 0 bei
# fehlenden Hooks ein leerer Sieg).
make_stub() {
  local name="$1" code="$2"
  cat >"$TEST_REPO/.githooks/hooks/pre-push/$name" <<STUB
#!/usr/bin/env bash
printf '%s\n' "$name" >> "$TEST_REPO/order.log"
exit $code
STUB
  chmod +x "$TEST_REPO/.githooks/hooks/pre-push/$name"
}

@test "Dispatcher endet mit Exit 0 und fuehrt Stub-Hooks in Reihenfolge aus" {
  make_stub 010-ok 0
  make_stub 020-ok 0

  cd "$TEST_REPO"
  run ./.githooks/autohook.sh install
  [ "$status" -eq 0 ]
  # Installierter Wrapper muss den Hook-Typ an den Dispatcher durchreichen.
  [ -x "$TEST_REPO/.git/hooks/pre-push" ]

  run ./.git/hooks/pre-push </dev/null

  [ "$status" -eq 0 ]
  # Beide Hooks müssen in Namensreihenfolge gelaufen sein, nicht nur
  # "Dispatcher irgendwie 0".
  [ -f "$TEST_REPO/order.log" ]
  [ "$(cat "$TEST_REPO/order.log")" = "$(printf '010-ok\n020-ok')" ]
}

@test "Dispatcher endet ungleich 0, wenn ein Stub-Hook mit 7 endet" {
  # Der Plan verlangt keine bestimmte Zahl, nur != 0. Tatsächlich
  # beobachteter Wert: 7 (der Dispatcher reicht den Hook-Exit-Code durch).
  make_stub 010-fail 7

  cd "$TEST_REPO"
  run ./.githooks/autohook.sh install
  [ "$status" -eq 0 ]

  run ./.git/hooks/pre-push </dev/null

  [ "$status" -ne 0 ]
  # Der Fehler muss vom Hook stammen, nicht von einem Dispatcher-Abbruch
  # vor der Hook-Ausführung.
  [ -f "$TEST_REPO/order.log" ]
  [ "$(cat "$TEST_REPO/order.log")" = "010-fail" ]
}
