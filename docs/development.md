# Development

## Setup
```sh
uv sync --all-packages                        # makes .venv with Python 3.12, see docs.astral.sh/uv
.venv/bin/python -m pytest prototype          # integration tests skip without a database
deploy/testbed/suite.sh                       # everything, over eight databases at once, about 90 seconds
```
`suite.sh` needs the test environment below, once.

## Test environment
`deploy/testbed/testbed.sh` runs Postgres, Redis and a fresh Immich on an internal network with no
published ports and no internet. Never develop against a live server.

```sh
T=deploy/testbed/testbed.sh
$T up
$T restore /path/to/immich-db-backup.sql.gz   # optional: realistic data for read and dry-run tests
$T ips                                        # container addresses
source local/testbed.env                      # generated password, not committed
```

Integration tests use a schema-only copy of the fresh instance:
```sh
$T psql postgres -c 'drop database if exists almanac_test' -c 'create database almanac_test'
docker exec almanac-test-db-1 sh -c "pg_dump -U postgres -s immich_probe |
  sed \"s/set_config('search_path', '', false)/set_config('search_path', 'public, pg_catalog', false)/\" |
  psql -q -U postgres -d almanac_test"
export ALMANAC_TEST_DSN=postgresql://postgres:$TEST_DB_PASSWORD@<db ip>:5432/almanac_test
```

A restored dump holds real people's data, including password hashes. Keep it on the machine it
came from and remove it with `testbed.sh down` when done.

## Running the pipeline
```sh
mkdir -p local && cp deploy/almanac.example.toml local/almanac.toml             # providers, models, budget, folders
export ALMANAC_CONFIG=local/almanac.toml ALMANAC_DSN=... IMMICH_DSN=...
python -m almanac migrate
python -m almanac check --user NAME                            # free
python -m almanac build --user NAME                            # free
python -m almanac serve --user NAME                            # prints the page's address
```
For everyday use, `deploy/compose.yml` runs everything with a database of its own: see [install](install.md). The code is in the image; add `-f deploy/compose.dev.yml` to use this folder's instead. `deploy/with-immich.yml` makes it a part of Immich's stack. `python -m almanac work --once` runs the worker by
hand. `deploy/testbed/probe_albums.sh` recreates the throwaway Immich and checks publishing, crash recovery and undo; with the name of another
probe it runs that one: `probe_links`, `probe_guests`, `probe_direct`, `probe_tags` (how many photos keep all their tags, for each way of writing them).

## Probing a new Immich version
Set `IMMICH_VERSION`, recreate the testbed, run `deploy/testbed/probe_sql_writes.py` and `probe_albums.sh`, check the web
and mobile apps, then add the version to `SUPPORTED_VERSIONS` in `prototype/almanac/source/db.py`.

## With an AI assistant
`CLAUDE.md` says what matters and where things are; the skills in `.claude/skills` hold the steps for tests, Immich, the schema, pages, models, installing and finding
faults. They are good reading for people too. Keep them true: a change that makes one wrong changes it as well.

## Before a commit
`deploy/check-private.sh` looks through what is staged for keys, ids and addresses, and for the names, places and hosts you list in `local/private.txt`, one regular expression a line.

## Rules
- No personal data, names, hostnames or library statistics in the repository. `local/` is ignored
  for deployment notes.
- Code from MIT, BSD or Apache projects may be reused with attribution. GPL and AGPL: ideas only.
