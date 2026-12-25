#!/usr/bin/env bash
# Pick family moments (first time only), then serve the local review page. Nothing is uploaded.
# BENCH_THUMBS: host folder that Immich mounts as its upload folder.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ ! -f eval/data/family/moments.json ]]; then
  : "${BENCH_THUMBS:?set to the host folder behind /usr/src/app/upload}"
  docker start almanac-test-ml-1 >/dev/null
  ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' almanac-test-ml-1)
  until curl -sf "http://$ip:3003/ping" >/dev/null; do sleep 1; done
  (cd eval && BENCH_ML_URL="http://$ip:3003" BENCH_PATHS="/usr/src/app/upload=$BENCH_THUMBS" \
    ../.venv/bin/python -m benchkit.family pick)
  docker stop almanac-test-ml-1 >/dev/null
fi
echo "Open this address (from another computer: ssh -L 8765:localhost:8765 to this server first). Ctrl-C stops it."
cd eval && exec ../.venv/bin/python -m benchkit.family review
