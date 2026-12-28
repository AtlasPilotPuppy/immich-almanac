---
name: almanac-diagnose
description: Find out why a running Almanac does not do what somebody expects - a run that is paused or stuck, a trip or photo that is missing, a name, tag or album that did not arrive in Immich, costs that look wrong, a slow page. Reads only.
---
# Look into a running Almanac

Read only, always:
```sh
a() { docker exec -i -e PGOPTIONS='-c default_transaction_read_only=on' almanac-db psql -U postgres -d almanac -P pager=off "$@"; }
i() { docker exec -i -e PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=30000' immich_postgres psql -U postgres -d immich -P pager=off "$@"; }
```
Counts, states and ids are enough. Do not open people's photos, print mail addresses, or show variables of containers.

| Question | Look |
|---|---|
| Is everything running? | `a -c "select name, at from almanac.alive"`; `docker ps`; `docker logs --since 1h almanac-runner` |
| Why does a run not go on? | `a -c "select id, state, problem, starts_at, limit_usd from almanac.work order by id desc limit 5"`. `ready` waits for a yes, `look` for Quick look, `asked` for a manager |
| What failed or waits? | `a -c "select kind, state, left(last_error, 100), count(*) from almanac.job where state <> 'done' group by 1,2,3 order by 4 desc"`. `dead` had five tries; the page has "Try again" under Queue |
| Where did the money go? | `a -c "select date(created_at), tier, model, status, count(*), sum(cost_usd) from almanac.model_call group by 1,2,3,4 order by 1 desc limit 20"`. `reserved` and `unknown` count until they are settled |
| Why is a photo not in the album? | the trip's page says it ("Left out"); in code `left.py`, `choose.py`. Before that: `reviewed_asset`, `refused_asset`, `held_asset` |
| Why is there no trip? | `moments/trips.py` and `docs/pipeline/moments-and-trips.md`: too few photos, no place, too near home, or photos copied in later with a wrong date |
| Did it arrive in Immich? | `change` (albums, stacks) and `written` (tags, stars, captions) against Immich's own tables. A key that is missing or may not: `last_error` of the job |
| Why did a choice change? | `heard` (what was taken from Immich, with `before`), `photo_mark` (a person's word), `trip_words` (texts) |

Then:
1. Find one example and follow it through from Immich's row to the page. Do not guess from the code alone.
2. Ask how many others have it. One photo may be chance, seventy are a cause.
3. Make it happen in the testbed, mend it there, and keep it as a test.
4. Tell what happened in plain words: what people see wrong now, whether it is still going on, what mends itself and what somebody has to do. Do not change the live data yourself.

Common: "Read-only file system" means that something is written outside `data_dir`, the only folder the programs may write to: change the code, not the mount. A new right in `roles.sql` that was not given yet shows up as something that is not seen, without an
error. A page that is slow only the first time was not warmed (`People.warm`).
