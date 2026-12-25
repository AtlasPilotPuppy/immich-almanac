#!/bin/sh
# Waits (up to a day) for the go-ahead on the review page, then asks three small models for first guesses.
# Sends nothing before that: family_suggest yields only sets listed in screened.json or already approved.
n=0
while [ ! -f /bench/data/family/screened.json ]; do n=$((n+1)); [ $n -gt 28800 ] && exit 1; sleep 3; done
exec python -B -m benchkit.run --arms fw-glm-flash,luna,fw-hy4-flash --tasks family_suggest --budget 10
