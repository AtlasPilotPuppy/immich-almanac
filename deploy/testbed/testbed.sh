#!/usr/bin/env bash
# Usage: testbed.sh up | restore <dump.sql.gz> | ips | psql <db> [args] | down
# "immich" is a restored copy of a real dump (read and dry-run tests).
# "immich_probe" is a fresh Immich for write experiments with synthetic users.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
envfile="$here/../../local/testbed.env"
if [[ ! -f $envfile ]]; then
  mkdir -p "$(dirname "$envfile")"
  (umask 077; echo "TEST_DB_PASSWORD=$(openssl rand -hex 24)" > "$envfile")
fi
dc() { docker compose --env-file "$envfile" -f "$here/compose.yml" "$@"; }
psqlc() { dc exec -T db psql -v ON_ERROR_STOP=1 -U postgres "$@"; }
case "${1:-}" in
  up)
    dc up -d db redis
    until dc exec -T db pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1; do sleep 2; done
    psqlc -d postgres -tAc "select 1 from pg_database where datname='immich_probe'" | grep -q 1 \
      || psqlc -d postgres -c 'create database immich_probe'
    dc up -d immich ;;
  restore)
    dump=${2:?dump file}
    # Immich dumps blank the search_path, which breaks the vector types on restore.
    gunzip -c "$dump" \
      | sed "s/SELECT pg_catalog.set_config('search_path', '', false);/SELECT pg_catalog.set_config('search_path', 'public, pg_catalog', true);/" \
      | dc exec -T db psql -q -U postgres -d immich > "$here/../../local/restore.log" 2>&1
    grep -c '^ERROR' "$here/../../local/restore.log" || true ;;
  ips)
    for s in db immich; do
      printf '%s ' "$s"; docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$(dc ps -q "$s")"
    done ;;
  psql) db=${2:?db}; shift 2; psqlc -d "$db" "$@" ;;
  down) dc down -v ;;
  *) sed -n '2,4p' "$0"; exit 1 ;;
esac
