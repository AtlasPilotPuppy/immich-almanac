# Install

For Immich 4.0.0 and 4.0.1 in Docker, on the same machine. Take a backup of Immich's database first. The steps use a folder `immich-almanac`; every command
runs in it.

## 1. Get it

```sh
git clone https://github.com/AtlasPilotPuppy/immich-almanac && cd immich-almanac
mkdir -p local/almanac-data/sheets local/almanac-data/score local/weather local/backup/nightly eval/data/places
```

The programs run as user 1000 in their containers. If you are somebody else: `sudo chown -R 1000:1000 local eval/data`. Make the folders before the first
start: a missing one stops it. Code and pages are built into an image; nothing else is needed on the machine.

## 2. Settings

```sh
cp deploy/almanac.example.toml local/almanac.toml
cp deploy/env.example deploy/.env && chmod 600 deploy/.env
```

- In `deploy/.env`: the passwords, the secret, `IMMICH_FILES` and `ALMANAC_FIRST`. The file says how to make each.
- In `local/almanac.toml`: under `[path_map]`, the same folder as `IMMICH_FILES`. Look at `consent_mode` and `budget_usd` too. Most other things can be changed on the page later.
- `immich_url` is where the **worker** reaches Immich. It is in a network of its own, so the name `immich-server` does not work there. The example goes through
  the port Immich publishes on this machine. If that is published on 127.0.0.1 only, or a firewall is in between, use an address the container can reach.

## 3. A login that can only read

As the superuser of Immich's database, once. Pass the password as a variable, so that it is in no command line:

```sh
export IMMICH_READ_PASSWORD="$(sed -n 's/^IMMICH_READ_PASSWORD=//p' deploy/.env)"
docker exec -i -e IMMICH_READ_PASSWORD immich_postgres psql -v ON_ERROR_STOP=1 -U postgres -d immich < deploy/roles.sql
```

It sees no password hashes, mail addresses or API keys, but everybody's photos, faces and texts, locked ones too: Almanac itself leaves those out.
`deploy/roles-write.sql` makes a second login for names, tags and stars. You do not need it: leave it out unless you want `db_write`.

## 4. Open data (optional, once)

Names of sights, airfields, ski areas and dishes, for captions. Whole-world files, so nobody learns where you were.

```sh
uv sync --all-packages --no-dev          # https://docs.astral.sh/uv
.venv/bin/python -m almanac.places eval/data/places
.venv/bin/python -m almanac.region eval/data/places
```

Then set `places_level` in `local/almanac.toml`.

## 5. Start

```sh
docker compose -f deploy/compose.yml up -d --build
docker logs almanac-page
```

`almanac-prepare` makes the tables and ends. Open the page (`http://127.0.0.1:8766`, or your proxy) and sign in with your Immich login. Then:

1. **Library check**: what is missing in your library.
2. **About you**: who lives with you, and whether your photos may go to a model.
3. **Settings**: from which day on, and the budget. It covers everybody together and can grow each month.
   Whoever you let in has no credits at first: give them some under **People**, or approve what they ask for under **Requests**. Leave room in the
   budget for work that starts by itself: it never uses what people were given.
4. **About you**, further down: your Immich key, needed to make albums. The page names the rights it needs; a key that may do more is refused.
5. **Runs**: plan one. Sorting is free, and you see the price before anything is sent.

## Others, and HTTPS

People type their Immich password into the page, so put it behind HTTPS before letting anybody in. The page listens on 127.0.0.1 only; point your reverse proxy at it.
Then say who the proxy is, or all visitors count as one, and wrong passwords of one lock out the others. With a proxy on the same machine: `ALMANAC_PROXY=private`. It is then
recognised by its private address, as in Immich, under Docker and under rootless Podman. Use that only while the page is published on 127.0.0.1. If you publish it on your home
network, give the address of the proxy instead: otherwise a device there could say it is somebody else, and escape the brake on wrong passwords from one place. The
brakes for each login and for all together hold in any case.

If Immich signs people in through OAuth, add `https://<this page>/signin/back` to the redirect addresses of **Immich's** client at your provider.

## As a part of Immich's stack

One stack to start, stop and update: see the head of `deploy/with-immich.yml`. Moving an existing installation there changes the name of the volume, so copy the data first.

## Podman

`deploy/image.sh` makes an image of a commit, named after it (`BUILDER=podman` builds it there); `ALMANAC_IMAGE` in `deploy/.env` chooses it. Every service names its user, and
none needs a capability, a mount or a namespace of its own.

## Update

```sh
docker exec almanac-db pg_dump -U postgres -Fc almanac > local/backup/before-update.dump
git pull
docker compose -f deploy/compose.yml up -d --build
```

To be able to go back, give each version its own image: `deploy/image.sh` prints its name, `ALMANAC_IMAGE` in `deploy/.env` chooses it, and then `up -d` without `--build`. Going back is
the name before in that line, and `up -d` again. Newer tables do not disturb an older version. A restart alone never brings new code.

New tables are added by themselves. **Before updating Immich**, look at `SUPPORTED_VERSIONS` in `prototype/almanac/source/db.py`: with another version Almanac stops and
says so, and goes on once it knows that version.

Some updates need a right that `almanac_ro` or `almanac_rw` did not have before. Running `deploy/roles.sql` (and `deploy/roles-write.sql`, if you use it) again is
harmless and gives it. Without `activity`, likes and comments are not seen; all else works.

## Backup and restore

`almanac-backup` writes a dump every night into `local/backup/nightly`, restores it once to see that it can be, and keeps 14. Keep `ALMANAC_SECRET` somewhere else: without
it the stored Immich keys cannot be opened, and people have to add them again. To go back to a dump:

```sh
docker compose -f deploy/compose.yml stop almanac-page almanac-runner almanac-worker
docker exec -i almanac-db pg_restore -U postgres -d almanac --clean --if-exists < local/backup/nightly/<file>
docker compose -f deploy/compose.yml start almanac-page almanac-runner almanac-worker
```

## Remove it

1. On the pages: undo albums and stacks you do not want to keep, and switch off "write back", which takes tags and stars away again. Let the worker finish.
2. `docker compose -f deploy/compose.yml down -v` deletes Almanac's containers **and its database**.
3. In Immich's database, for `almanac_ro` and, if you made it, `almanac_rw`: `DROP OWNED BY almanac_ro; DROP ROLE almanac_ro;`
4. Delete the keys named for Almanac in each person's Immich account.
