#!/bin/sh
# Runs once, on the first start of an empty data directory.
set -eu
APP_PW="$(cat /run/secrets/app_pg_password)"
OWNER_PW="$(cat /run/secrets/owner_pg_password)"
N8N_PW="$(cat /run/secrets/n8n_pg_password)"
CAMUNDA_PW="$(cat /run/secrets/camunda_pg_password)"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE ROLE copilot_owner LOGIN PASSWORD '${OWNER_PW}'   NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE copilot_app   LOGIN PASSWORD '${APP_PW}'     NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE n8n           LOGIN PASSWORD '${N8N_PW}'     NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE ROLE camunda       LOGIN PASSWORD '${CAMUNDA_PW}' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE copilot OWNER copilot_owner ENCODING 'UTF8';
CREATE DATABASE n8n     OWNER n8n           ENCODING 'UTF8';
CREATE DATABASE camunda OWNER camunda       ENCODING 'UTF8';
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname copilot <<SQL
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
REVOKE ALL ON DATABASE copilot FROM PUBLIC;
GRANT CONNECT ON DATABASE copilot TO copilot_app;
GRANT ALL ON SCHEMA public TO copilot_owner;
GRANT USAGE ON SCHEMA public TO copilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE copilot_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO copilot_app;
ALTER DEFAULT PRIVILEGES FOR ROLE copilot_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO copilot_app;
SQL
