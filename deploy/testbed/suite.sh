#!/usr/bin/env bash
# The whole test suite, dealt test by test over several databases at once: about a minute and a half. deploy/testbed/suite.sh [test files]
# Needs the test environment (testbed.sh up) and the schema-only copy almanac_test, see docs/development.md. JOBS=8 at most: Postgres takes 100 connections.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a; . local/testbed.env; set +a
jobs=${JOBS:-8} out=$(mktemp -d); trap 'rm -rf "$out"' EXIT
ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' almanac-test-db-1)
psql() { docker exec almanac-test-db-1 psql -v ON_ERROR_STOP=1 -qAt -U postgres "$@"; }
name() { [ "$1" = 1 ] && echo almanac_test || echo "almanac$1_test"; }
[ -n "$(psql -c "select 1 from pg_database where datname='almanac_test'")" ] || { echo "make almanac_test first: docs/development.md"; exit 1; }
for n in $(seq 2 "$jobs"); do
  [ -n "$(psql -c "select 1 from pg_database where datname='$(name "$n")'")" ] || psql -c "create database $(name "$n") template almanac_test"
done
export PYTHONPATH=$PWD/prototype
.venv/bin/python -m pytest --collect-only -q "${@:-prototype/tests}" 2>/dev/null | grep :: | sed 's/^tests/prototype\/tests/; s/\[.*//' | awk '!s[$0]++' > "$out/tests"
pids=()
for n in $(seq "$jobs"); do
  mapfile -t some < <(awk -v n="$n" -v of="$jobs" 'NR % of == n - 1' "$out/tests")
  [ ${#some[@]} -gt 0 ] || continue
  ALMANAC_TEST_DSN="postgresql://postgres:$TEST_DB_PASSWORD@$ip:5432/$(name "$n")" .venv/bin/python -m pytest -q --tb=short "${some[@]}" > "$out/$n" 2>&1 & pids+=($!)
done
[ $# -gt 0 ] || { .venv/bin/python -m pytest -q eval > "$out/eval" 2>&1 & pids+=($!); }
bad=0; for p in "${pids[@]}"; do wait "$p" || bad=1; done
if [ $bad = 1 ]; then grep -hE '^(E  |FAILED|ERROR)|failed|error' "$out"/[0-9e]* | grep -v postgresql:// | head -60; fi
grep -hoE '[0-9]+ (passed|failed|errors?|skipped)' "$out"/[0-9e]* | awk '{n[$2] += $1} END {for (k in n) print n[k], k}'
exit $bad
