---
name: almanac-test
description: Test Almanac - run the suite in parallel or one file, make the test databases, start the throwaway Immich and its probes, check pages in a browser. Use before saying that anything works, and when a test hangs, is skipped or cannot connect.
---
# Test Almanac

## The suite
```sh
deploy/testbed/suite.sh                                     # all, over 8 databases, about 90 s
deploy/testbed/suite.sh prototype/tests/test_heard.py       # some files
JOBS=4 deploy/testbed/suite.sh                              # on a small machine
```
It needs `deploy/testbed/testbed.sh up` and the schema-only copy `almanac_test`; how to make both is in `docs/development.md`. It copies the other
databases itself. Do not run the web build or a probe beside it: timings get worse and Postgres runs out of connections.

- `skipped` means there was no `ALMANAC_TEST_DSN`. **A skipped test is not a passed one.**
- Tests wipe their database. `conftest.py` refuses names that do not end in `_test`; keep it so.
- One database cannot serve two test runs at once: they drop each other's schema, which looks like a hang or "relation does not exist".

## Writing one
- `conn` gives an empty, migrated schema; `world` in `test_pipeline.py` two people with libraries, trips and photos. `Site(world.pipe, world.a)` is the page as one
  person sees it: `site.post("heard", {})`.
- Say in the name what must hold. Invent all names and places.
- Test twice in a row, cut off halfway, and as somebody who may not. A stand-in for Immich answers at once and in order; the real one does not: probe that.

## Against a real Immich
`bash deploy/testbed/probe_albums.sh` empties the throwaway database `immich_probe`, starts a fresh Immich and runs `probe_albums.py`; with a name it runs that
one: `probe_links`, `probe_guests`, `probe_direct`, `probe_tags`. Stop it afterwards: `docker stop almanac-test-immich-1`.
When an answer depends on timing, print how many of how many, not one yes or no.

## Pages
`(cd web && npx tsc --noEmit && npx eslint components app lib && npm run build)`, then `python -m almanac serve --user NAME --port 8799` against test data and look with
Playwright at 1400 and at 390 pixels wide. Check that `document.documentElement.scrollWidth - innerWidth` is 0, that the console has no errors, and dark mode.
Replace answers with `route('**/api/...')` to see states that the data does not have. Photos of real people: replace the pictures before taking a screenshot.
