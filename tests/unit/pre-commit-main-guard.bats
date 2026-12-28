#!/usr/bin/env bats
# Tests für den pre-commit-Hook .githooks/hooks/pre-commit/090-main-commit-guard.
#
# Vertrag (Ticket E2-2026-12-28-SYNC-REGEL):
#   - Direkte Commits auf `main` werden abgelehnt (Exit != 0, kein Commit).
#   - Merge-Commits auf `main` (MERGE_HEAD vorhanden) bleiben erlaubt,
#     auch in einem verknüpften Worktree (MERGE_HEAD liegt dort im
#     worktree-eigenen Git-Verzeichnis, nicht im Common Dir).
#   - Commits auf anderen Branches und auf detached HEAD sind erlaubt.
#
# Der Hook wird als .git/hooks/pre-commit in ein temporäres Test-Repo
# kopiert; fehlt die Quelle im Worktree, ist der Test rot (Setup-Return 1).
# Der Basis-Commit entsteht vor der Hook-Installation, damit das Fixture
# nicht selbst am Guard scheitert. Alle Temporärpfade liegen unter
# <worktree>/tmp/ (gitignored); Aufräumen per `find -depth -delete`
# (rm ist für diese Lane gesperrt).

setup() {
  WT_ROOT="$(cd "$BATS_TEST_DIRNAME/../.." && pwd -P)"
  GUARD_SRC="$WT_ROOT/.githooks/hooks/pre-commit/090-main-commit-guard"
  if [ ! -f "$GUARD_SRC" ]; then
    # Kein `fail`: bats-core ohne bats-assert stellt es nicht bereit.
    # Ein Setup-Return ungleich 0 markiert den Test als fehlgeschlagen.
    printf '090-main-commit-guard nicht gefunden: %s\n' "$GUARD_SRC" >&2
    return 1
  fi

  SCRATCH="$WT_ROOT/tmp/main-guard-bats.$BATS_TEST_NUMBER"
  # Reste eines abgebrochenen früheren Laufs entfernen, damit HEAD- und
  # Merge-Marker nicht aus einem alten Lauf stammen können.
  if [ -d "$SCRATCH" ]; then
    find "$SCRATCH" -depth -delete
  fi
  TEST_REPO="$SCRATCH/repo"
  mkdir -p "$SCRATCH/tmpdir"
  export TMPDIR="$SCRATCH/tmpdir"

  # --template= unterdrückt globale Hook-Templates; -b main macht den
  # Startbranch unabhängig von init.defaultBranch deterministisch.
  git init -q --template= -b main "$TEST_REPO"
  mkdir -p "$TEST_REPO/.git/hooks"
  git -C "$TEST_REPO" config user.name "Prover Test"
  git -C "$TEST_REPO" config user.email "prover@example.invalid"
  git -C "$TEST_REPO" config commit.gpgsign false
  # Globale core.hooksPath darf den kopierten Hook nicht verdecken; der
  # absolute Pfad gilt auch für verknüpfte Worktrees dieses Repos.
  git -C "$TEST_REPO" config core.hooksPath "$TEST_REPO/.git/hooks"

  seed_basis_commit
  cp "$GUARD_SRC" "$TEST_REPO/.git/hooks/pre-commit"
  chmod +x "$TEST_REPO/.git/hooks/pre-commit"
}

teardown() {
  if [ -n "${SCRATCH:-}" ] && [ -d "$SCRATCH" ]; then
    find "$SCRATCH" -depth -delete
  fi
}

# Basis-Commit auf main, bevor der Guard installiert wird (Fixture).
seed_basis_commit() {
  printf 'basis\n' >"$TEST_REPO/inhalt.txt"
  git -C "$TEST_REPO" add inhalt.txt
  git -C "$TEST_REPO" commit -q -m "Basis-Commit"
}

# Feature-Branch mit einem Commit; lässt main frei für Merge-Tests.
commit_auf_feature() {
  local branch="$1"
  git -C "$TEST_REPO" checkout -q -b "$branch"
  printf '%s\n' "$branch" >"$TEST_REPO/inhalt.txt"
  git -C "$TEST_REPO" add inhalt.txt
  git -C "$TEST_REPO" commit -q -m "Commit auf $branch"
}

# Verknüpfter Worktree auf main; der Haupt-Checkout gibt main dafür frei.
worktree_auf_main() {
  git -C "$TEST_REPO" checkout -q --detach
  git -C "$TEST_REPO" worktree add -q "$SCRATCH/wt" main
}

@test "Commit auf Feature-Branch wird zugelassen" {
  git -C "$TEST_REPO" checkout -q -b feature-frei
  printf 'feature\n' >"$TEST_REPO/inhalt.txt"
  git -C "$TEST_REPO" add inhalt.txt

  run git -C "$TEST_REPO" commit -m "Commit auf Feature-Branch"

  [ "$status" -eq 0 ]
  # Der Commit muss wirklich entstanden sein, nicht nur Exit 0.
  [ "$(git -C "$TEST_REPO" log -1 --format=%s)" = "Commit auf Feature-Branch" ]
  [ "$(git -C "$TEST_REPO" rev-list --count HEAD)" -eq 2 ]
  [ "$(git -C "$TEST_REPO" branch --show-current)" = "feature-frei" ]
}

@test "Direkter Commit auf main wird blockiert" {
  local head_before count_before
  head_before="$(git -C "$TEST_REPO" rev-parse HEAD)"
  count_before="$(git -C "$TEST_REPO" rev-list --count HEAD)"
  printf 'direkt auf main\n' >"$TEST_REPO/inhalt.txt"
  git -C "$TEST_REPO" add inhalt.txt

  run git -C "$TEST_REPO" commit -m "Direkter Commit auf main"

  [ "$status" -ne 0 ]
  # Kein Commit entstanden: HEAD und Commit-Zahl unverändert.
  [ "$(git -C "$TEST_REPO" rev-parse HEAD)" = "$head_before" ]
  [ "$(git -C "$TEST_REPO" rev-list --count HEAD)" = "$count_before" ]
  [ "$(git -C "$TEST_REPO" branch --show-current)" = "main" ]
}

@test "Merge --no-ff eines Feature-Branches auf main wird zugelassen" {
  commit_auf_feature feature-merge
  git -C "$TEST_REPO" checkout -q main

  run git -C "$TEST_REPO" merge --no-ff feature-merge -m "Merge feature-merge"

  [ "$status" -eq 0 ]
  # Merge-Commit mit zwei Parents auf main, nicht nur ein Fast-Forward.
  [ "$(git -C "$TEST_REPO" branch --show-current)" = "main" ]
  [ "$(git -C "$TEST_REPO" log -1 --format=%s)" = "Merge feature-merge" ]
  [ "$(git -C "$TEST_REPO" rev-list --parents -n 1 HEAD | wc -w)" -eq 3 ]
}

@test "Commit auf detached HEAD wird zugelassen" {
  git -C "$TEST_REPO" checkout -q --detach
  printf 'detached\n' >"$TEST_REPO/inhalt.txt"
  git -C "$TEST_REPO" add inhalt.txt

  run git -C "$TEST_REPO" commit -m "Commit auf detached HEAD"

  [ "$status" -eq 0 ]
  [ "$(git -C "$TEST_REPO" log -1 --format=%s)" = "Commit auf detached HEAD" ]
  [ "$(git -C "$TEST_REPO" rev-list --count HEAD)" -eq 2 ]
  # Weiterhin detached, kein Branch-Wechsel durch den Hook.
  [ -z "$(git -C "$TEST_REPO" branch --show-current)" ]
}

@test "Merge-Commit auf main im verknüpften Worktree wird zugelassen" {
  commit_auf_feature feature-wt
  worktree_auf_main

  run git -C "$SCRATCH/wt" merge --no-ff feature-wt -m "Merge feature-wt"

  [ "$status" -eq 0 ]
  # MERGE_HEAD liegt im worktree-eigenen Git-Dir; der Guard muss es dort
  # auflösen und den Merge-Commit durchlassen.
  [ "$(git -C "$SCRATCH/wt" branch --show-current)" = "main" ]
  [ "$(git -C "$SCRATCH/wt" log -1 --format=%s)" = "Merge feature-wt" ]
  [ "$(git -C "$SCRATCH/wt" rev-list --parents -n 1 HEAD | wc -w)" -eq 3 ]
}

@test "Direkter Commit auf main im verknüpften Worktree wird blockiert" {
  worktree_auf_main
  local head_before
  head_before="$(git -C "$SCRATCH/wt" rev-parse HEAD)"
  printf 'direkt im worktree\n' >"$SCRATCH/wt/inhalt.txt"
  git -C "$SCRATCH/wt" add inhalt.txt

  run git -C "$SCRATCH/wt" commit -m "Direkter Commit im Worktree"

  [ "$status" -ne 0 ]
  # Beweis, dass der Guard im Worktree überhaupt läuft: Ohne diesen
  # Gegencheck wäre der Merge-Test oben ein leerer Sieg.
  [ "$(git -C "$SCRATCH/wt" rev-parse HEAD)" = "$head_before" ]
  [ "$(git -C "$SCRATCH/wt" rev-list --count HEAD)" -eq 1 ]
}
