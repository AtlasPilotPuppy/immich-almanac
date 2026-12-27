#!/bin/bash
# Runs once, when the database is empty. The role owns its database and nothing else.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -v password="$ALMANAC_DB_PASSWORD" -U postgres <<'SQL'
CREATE ROLE almanac_app LOGIN PASSWORD :'password';
CREATE DATABASE almanac OWNER almanac_app;
\c almanac
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER ROLE almanac_app SET search_path = almanac;
SQL
