---
name: almanac-schema
description: Change Almanac's own database - a new table, column or index, a migration and its way back, or a query that is slow. Use for anything under contracts/migrations.
---
# Change the schema

1. Two files with the next number: `contracts/migrations/00NN_word.up.sql` and `.down.sql`. A migration that has been pushed is never edited.
2. Only the schema `almanac`. No foreign keys into `public`: Almanac's database is not Immich's. Keep ids of photos and people as `uuid` without one.
3. A comment behind each column that says what it means, and what NULL means. Lists of allowed words as `CHECK`.
4. A new column gets a default, so that programs still running the old code go on working until they are restarted.
5. Put the name into both lists of `prototype/tests/test_integration.py` (the way back, newest first; the way there, newest last).
6. One row in the table of `docs/data-model.md`.
7. `deploy/testbed/suite.sh prototype/tests/test_integration.py`: up, down and up again.

`almanac-prepare` applies them at the start; the programs wait for it (`store.ready`). Nobody runs them by hand on a live server.

If photos that are sorted already should come out differently, also raise `RULES` in `watch.py`: every library is then sorted once more, for free.

## A slow query
Measure before changing: `EXPLAIN (ANALYZE, BUFFERS)` in the test copy. Then, in this order: ask once instead of for each photo (`= ANY(%s)`, `ImmichDB.once()`), write only the rows that
differ, add an index in `almanac`. In Immich's tables use the indexes that are there. A sort of 150,000 photos that deletes and inserts what is the same makes tens of
thousands of dead rows each time. Compare the result before and after, not only the time.
