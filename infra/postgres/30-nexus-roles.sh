#!/usr/bin/env bash
set -euo pipefail

if (( ${#NEXUS_DB_ADMIN_PASSWORD} < 24 || ${#NEXUS_DB_APP_PASSWORD} < 24 || ${#NEXUS_DB_MIGRATOR_PASSWORD} < 24 )); then
  echo 'NEXUS database passwords must each contain at least 24 characters' >&2
  exit 1
fi
if [[ "$NEXUS_DB_ADMIN_PASSWORD" == "$NEXUS_DB_APP_PASSWORD" || "$NEXUS_DB_ADMIN_PASSWORD" == "$NEXUS_DB_MIGRATOR_PASSWORD" || "$NEXUS_DB_APP_PASSWORD" == "$NEXUS_DB_MIGRATOR_PASSWORD" ]]; then
  echo 'NEXUS database roles require distinct passwords' >&2
  exit 1
fi

psql -X --no-password --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv migrator_password NEXUS_DB_MIGRATOR_PASSWORD
\getenv app_password NEXUS_DB_APP_PASSWORD

BEGIN;
CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public;
CREATE ROLE nexus_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE nexus_app LOGIN PASSWORD :'app_password';

REVOKE ALL ON DATABASE nexus FROM PUBLIC;
GRANT CONNECT ON DATABASE nexus TO nexus_migrator, nexus_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

CREATE SCHEMA nexus AUTHORIZATION nexus_migrator;
GRANT USAGE ON SCHEMA nexus TO nexus_app;
COMMIT;
SQL
