#!/usr/bin/env bash
# Linting: shellcheck services/db/01-init.sh
# Testing: pytest tests/e2e/
# Frameworks: shellcheck, postgresql
set -euo pipefail

# Initialisiert das Anwendungsschema und die Least-Privilege-Monitoring-Rolle
# für den OpenTelemetry-Collector. Das Skript läuft einmalig im offiziellen
# PostgreSQL-Init-Verzeichnis des Datenbank-Containers.

if [[ -z "${POSTGRES_USER:-}" || -z "${POSTGRES_DB:-}" ]]; then
  echo "POSTGRES_USER und POSTGRES_DB müssen gesetzt sein." >&2
  exit 1
fi

: "${OTEL_MONITOR_PASSWORD:?OTEL_MONITOR_PASSWORD muss gesetzt sein.}"
otel_monitor_user="${OTEL_MONITOR_USER:-otel_monitor}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE TABLE IF NOT EXISTS calculations (
    id BIGSERIAL PRIMARY KEY,
    calculation_id UUID NOT NULL UNIQUE,
    operand_a NUMERIC(24, 10) NOT NULL,
    operator VARCHAR(1) NOT NULL CHECK (operator IN ('+', '-', '*', '/')),
    operand_b NUMERIC(24, 10) NOT NULL,
    result NUMERIC(36, 10) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    owner_sub TEXT,
    owner_name TEXT,
    status TEXT NOT NULL DEFAULT 'done',
    CONSTRAINT chk_no_div_zero CHECK (NOT (operator = '/' AND operand_b = 0)),
    CONSTRAINT chk_calculations_status CHECK (status IN ('done', 'error', 'timeout'))
);

CREATE INDEX IF NOT EXISTS idx_calculations_created_at_desc
    ON calculations (created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_calculations_owner_created_at_desc
    ON calculations (owner_sub, created_at DESC, id DESC);
SQL

# Rolle anlegen, falls sie fehlt; anschließend Passwort und Login-Recht
# idempotent setzen. psql-Variablen werden korrekt SQL-escaped übergeben.
psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v otel_user="$otel_monitor_user" \
  -v otel_pw="$OTEL_MONITOR_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'otel_user', :'otel_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'otel_user')
\gexec

ALTER ROLE :"otel_user" WITH LOGIN PASSWORD :'otel_pw';
GRANT pg_monitor TO :"otel_user";
SQL
