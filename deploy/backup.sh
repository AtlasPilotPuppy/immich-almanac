#!/bin/bash
# Every night: a dump, restored into a scratch database to see that it can be. One that cannot is kept as .bad and said in the log.
#   backup.sh          for ever, at 02:30 UTC
#   backup.sh once     now
set -uo pipefail
umask 077
one() {
  local at; at=$(date -u +%Y%m%d-%H%M); local file=/backups/almanac-$at.dump
  if pg_dump -Fc -d almanac -f "$file.part" &&
     psql -qX -d postgres -c 'DROP DATABASE IF EXISTS almanac_restore' -c 'CREATE DATABASE almanac_restore' &&
     pg_restore --no-owner --no-privileges --exit-on-error -d almanac_restore "$file.part"; then
    local count="SELECT string_agg(t, ' ') FROM (SELECT concat(relname) t FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE nspname = 'almanac' AND relkind = 'r' ORDER BY 1) x"
    if [[ $(psql -qAtX -d almanac -c "$count") == "$(psql -qAtX -d almanac_restore -c "$count")" ]] && [[ $(psql -qAtX -d almanac_restore -c 'SELECT count(*) FROM almanac.schema_migration') -gt 0 ]]; then
      mv "$file.part" "$file"; echo "$at: saved and restored, $(du -h "$file" | cut -f1)"
    fi
  fi
  psql -qX -d postgres -c 'DROP DATABASE IF EXISTS almanac_restore'
  # The page tells how old the last good one is.
  psql -qX -d almanac -v about="{\"ok\": $([[ -f $file ]] && echo true || echo false), \"size\": \"$(du -h "$file" 2>/dev/null | cut -f1)B\", \"kept\": ${KEEP:-14}}" <<<"INSERT INTO almanac.alive (name, about) VALUES ('backup', :'about') ON CONFLICT (name) DO UPDATE SET about = excluded.about, at = now()"
  if [[ ! -f $file ]]; then [[ -f $file.part ]] && mv "$file.part" "$file.bad"; echo "$at: FAILED" >&2; return 1; fi
  # Only our own nightly dumps, and never the last good ones.
  ls -1 /backups/almanac-????????-????.dump | sort | head -n -"${KEEP:-14}" | xargs -r rm --
}
[[ ${1:-} == once ]] && { one; exit; }
trap 'exit 0' TERM INT
[[ -n $(ls /backups/almanac-*.dump 2>/dev/null) ]] || one
while true; do
  next=$(date -u -d 'today 02:30' +%s); now=$(date -u +%s); (( next <= now )) && next=$(date -u -d 'tomorrow 02:30' +%s)
  sleep $((next - now)) & wait $!
  one
done
