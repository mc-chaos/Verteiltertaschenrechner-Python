# Linting: shellcheck tests/unit/test_clean_tmp.bats
# Testing: bats tests/unit/test_clean_tmp.bats
# Frameworks: shellcheck, bats
#
# Prueft scripts/clean-tmp.sh in einer Wegwerf-Sandbox unter tmp/: alte,
# verwaiste Eintraege werden entfernt, geschuetzte Standardziele
# (otlp-tls/, otlp-tls-private/, containers-pasta.conf) aber nie.

setup() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
  export TMPDIR="${REPO_ROOT}/tmp"
  mkdir -p "${TMPDIR}"
  SANDBOX="${TMPDIR}/clean-tmp-${BATS_TEST_NUMBER}"
  rm -rf "${SANDBOX}"
  mkdir -p "${SANDBOX}/scripts" "${SANDBOX}/tmp"
  cp "${REPO_ROOT}/scripts/clean-tmp.sh" "${SANDBOX}/scripts/clean-tmp.sh"
  chmod +x "${SANDBOX}/scripts/clean-tmp.sh"
  git init -q "${SANDBOX}"
}

teardown() {
  rm -rf "${SANDBOX}"
}

# Setzt den Aenderungszeitpunkt auf zwei Stunden in die Vergangenheit, damit
# ein Eintrag unabhaengig vom Alter der Sandbox ein Kandidat waere.
_make_old() {
  touch -d '2 hours ago' -- "$@"
}

@test "clean-tmp.sh ueberspringt alte TLS- und Pasta-Eintraege unter tmp/" {
  mkdir -p "${SANDBOX}/tmp/otlp-tls" "${SANDBOX}/tmp/otlp-tls-private"
  printf 'cert\n' >"${SANDBOX}/tmp/otlp-tls/ca.crt"
  printf 'key\n' >"${SANDBOX}/tmp/otlp-tls-private/ca.key"
  printf 'network=default\n' >"${SANDBOX}/tmp/containers-pasta.conf"
  _make_old \
    "${SANDBOX}/tmp/otlp-tls/ca.crt" \
    "${SANDBOX}/tmp/otlp-tls-private/ca.key" \
    "${SANDBOX}/tmp/containers-pasta.conf" \
    "${SANDBOX}/tmp/otlp-tls" \
    "${SANDBOX}/tmp/otlp-tls-private"

  run bash "${SANDBOX}/scripts/clean-tmp.sh" --apply

  [ "$status" -eq 0 ]
  [ -f "${SANDBOX}/tmp/otlp-tls/ca.crt" ]
  [ -f "${SANDBOX}/tmp/otlp-tls-private/ca.key" ]
  [ -f "${SANDBOX}/tmp/containers-pasta.conf" ]
  [[ "$output" == *"Übersprungen (geschützt): ${SANDBOX}/tmp/otlp-tls"* ]]
  [[ "$output" == *"Übersprungen (geschützt): ${SANDBOX}/tmp/otlp-tls-private"* ]]
  [[ "$output" == *"Übersprungen (geschützt): ${SANDBOX}/tmp/containers-pasta.conf"* ]]
  [[ "$output" == *"Zusammenfassung: 0 Kandidat(en)"* ]]
}

@test "clean-tmp.sh entfernt weiterhin normale alte Eintraege unter tmp/" {
  printf 'verwaist\n' >"${SANDBOX}/tmp/verwaist.txt"
  _make_old "${SANDBOX}/tmp/verwaist.txt"

  run bash "${SANDBOX}/scripts/clean-tmp.sh" --apply

  [ "$status" -eq 0 ]
  [ ! -e "${SANDBOX}/tmp/verwaist.txt" ]
  [[ "$output" == *"Gelöscht (Datei): ${SANDBOX}/tmp/verwaist.txt"* ]]
}
