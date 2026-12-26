#!/usr/bin/env bash
# Pick family moments (first time only), then serve the local review page. Nothing is uploaded.
# BENCH_THUMBS: host folder that Immich mounts as its upload folder.
set -euo pipefail
cd "$(dirname "$0")/../.."
export BENCH_FAMILY=${BENCH_FAMILY:-family}  # family-large: the second, larger sample
folder=eval/data/$BENCH_FAMILY
db() {  # run a benchkit.family step that reads the restored database
  docker start almanac-test-db-1 >/dev/null
  until docker exec almanac-test-db-1 pg_isready -U postgres -h 127.0.0.1 >/dev/null 2>&1; do sleep 1; done
  ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' almanac-test-db-1)
  (set -a; . local/testbed.env; cd eval
   BENCH_DSN="host=$ip user=postgres password=$TEST_DB_PASSWORD dbname=immich" ../.venv/bin/python -m benchkit.family "$1")
  docker stop almanac-test-db-1 >/dev/null
}
if [[ ! -f $folder/moments.json ]]; then
  : "${BENCH_THUMBS:?set to the host folder behind /usr/src/app/upload}"
  [[ -f local/family-vectors/traits.json ]] || db traits
  docker start almanac-test-ml-1 >/dev/null
  ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' almanac-test-ml-1)
  until curl -sf "http://$ip:3003/ping" >/dev/null; do sleep 1; done
  (cd eval && BENCH_ML_URL="http://$ip:3003" BENCH_PATHS="/usr/src/app/upload=$BENCH_THUMBS" \
    ../.venv/bin/python -m benchkit.family "$([[ $BENCH_FAMILY == family ]] && echo pick || echo pick-large)")
  docker stop almanac-test-ml-1 >/dev/null
fi
[[ -f $folder/tiles.json ]] || db odd
echo "Open this address (from another computer: ssh -L 8765:localhost:8765 to this server first). Ctrl-C stops it."
cd eval && exec ../.venv/bin/python -m benchkit.family review
