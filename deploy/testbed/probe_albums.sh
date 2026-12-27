#!/usr/bin/env bash
# Recreate the throwaway Immich database, then run a probe against it: probe_albums.py, or the one named.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a; . local/testbed.env; set +a
ip() { docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$1"; }
docker stop -t 5 almanac-test-immich-1 >/dev/null
docker exec almanac-test-db-1 psql -q -U postgres -c 'drop database if exists immich_probe with (force)' -c 'create database immich_probe'
docker start almanac-test-immich-1 >/dev/null
url="http://$(ip almanac-test-immich-1):2283"
for _ in $(seq 60); do curl -sf "$url/api/server/ping" >/dev/null && break; sleep 1; done
PROBE_URL=$url PROBE_DSN="host=$(ip almanac-test-db-1) user=postgres password=$TEST_DB_PASSWORD dbname=immich_probe" \
  PYTHONPATH=deploy/testbed PROBE_PASSWORD=unused .venv/bin/python "deploy/testbed/${1:-probe_albums}.py"
