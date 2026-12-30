#!/usr/bin/env bash
# An image from a commit, named after it: localhost/almanac:<commit>. What is not committed is not in it.   deploy/image.sh [commit]
# BUILDER=podman builds it there instead of in Docker.
set -euo pipefail
cd "$(dirname "$0")/.."
commit=$(git rev-parse --verify --short=10 "${1:-HEAD}^{commit}") from=$(mktemp -d); trap 'rm -rf "$from"' EXIT
git archive "$commit" | tar -x -C "$from"
"${BUILDER:-docker}" build -f "$from/deploy/Dockerfile" -t "localhost/almanac:$commit" --label "org.opencontainers.image.revision=$commit" "$from"
echo "localhost/almanac:$commit"
