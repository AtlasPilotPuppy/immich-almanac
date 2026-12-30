#!/usr/bin/env bash
# Looks for private data in what is staged. Run it before every commit: this repository is public.
# Names, places and hosts of your own installation, one regular expression a line, go into local/private.txt, which is never committed.
set -euo pipefail
cd "$(dirname "$0")/.."
always='[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-|BEGIN [A-Z ]*PRIVATE|sk-[A-Za-z0-9]{12}|fw_[A-Za-z0-9]{12}|gh[pousr]_[A-Za-z0-9]{12}|192\.168\.([1-9]|0\.[1-9])|\.ts\.net|/home/[a-z]+/'
own=$( [ -f local/private.txt ] && grep -vE '^(#|$)' local/private.txt | paste -sd'|' || true)
[ -n "$own" ] || echo "note: no local/private.txt, so only keys, ids and addresses are looked for" >&2
if hits=$(git diff --cached -- . ':!deploy/check-private.sh' | grep '^+' | grep -niE "$always${own:+|$own}"); then
  echo "private?"; cut -c1-160 <<< "$hits"; exit 1
fi
echo "nothing private found in what is staged"
