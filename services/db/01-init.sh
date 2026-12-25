#!/usr/bin/env bash
# Linting: shellcheck services/db/01-init.sh
# Testing: keine direkten Tests; indirekt über tests/e2e/ (Stack-Start führt das Init-Skript im DB-Container aus)
# Frameworks: shellcheck, postgresql
set -euo pipefail

# Legt die Least-Privilege-Monitoring-Rolle für den OpenTelemetry-Collector an.
# Das Anwendungsschema entsteht ausschließlich aus services/db/migrations/
# (000 Basis-Tabelle, danach 001-005), angewendet beim Backend-Start.
# Das Skript läuft einmalig im offiziellen PostgreSQL-Init-Verzeichnis des
# Datenbank-Containers.

if [[ -z "${POSTGRES_USER:-}" || -z "${POSTGRES_DB:-}" ]]; then
  echo "POSTGRES_USER und POSTGRES_DB müssen gesetzt sein." >&2
  exit 1
fi

: "${OTEL_MONITOR_PASSWORD:?OTEL_MONITOR_PASSWORD muss gesetzt sein.}"
otel_monitor_user="${OTEL_MONITOR_USER:-otel_monitor}"

# Rolle anlegen, falls sie fehlt; anschließend Passwort und Login-Recht
# idempotent setzen. psql-Variablen werden korrekt SQL-escaped übergeben.
psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v otel_user="$otel_monitor_user" \
  -v otel_pw="$OTEL_MONITOR_PASSWORD" \
  -v app_db="$POSTGRES_DB" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'otel_user', :'otel_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'otel_user')
\gexec

ALTER ROLE :"otel_user" WITH LOGIN PASSWORD :'otel_pw';
GRANT pg_monitor TO :"otel_user";

-- search_path fest pinnen, damit nutzerbeschreibbare Schemas die eingebauten
-- Funktionen/Objekte (z. B. public, pg_catalog) nicht überlagern können.
ALTER DATABASE :"app_db" SET search_path = public, pg_catalog;
SQL
