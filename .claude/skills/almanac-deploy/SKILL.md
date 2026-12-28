---
name: almanac-deploy
description: Bring a finished change to a running Almanac - image, code, pages, settings of the database, restart by the owner, checks afterwards, and the way back; also commit and push to the public repository. Use when asked to install, deploy, update, release, commit or push.
---
# Bring it to a server

`local/deployment.md` (not in the repository) says how this installation is started, where its files are and what its owner runs. Read it first.

## Before
1. `deploy/testbed/suite.sh`; `tsc`, `eslint` and `npm run build`. Everything passes, nothing skipped.
2. What does this change need that a restart does not give? A new package (image), a new grant (`roles*.sql`), a compose setting (also in a copy of the compose file beside Immich's), a new
   variable. Write it down for the owner, and in `docs/install.md` if others need it too.
3. A dump: `docker exec almanac-db pg_dump -U postgres -Fc almanac > local/backup/before-<word>.dump`.

## Put it there: image first, then code
The code is mounted into the containers, the packages are in the image. **New code with an old image does not start**, and a container may restart by itself at any time.
```sh
docker build -t almanac:next deploy                       # only if deploy/Dockerfile or pyproject.toml changed
docker run --rm -v "$PWD/prototype:/almanac/prototype:ro" -v "$PWD/contracts:/almanac/contracts:ro" --entrypoint python almanac:next -c "import almanac.__main__, almanac.web.app, almanac.worker, almanac.watch"
docker tag almanac:local almanac:before-<word> && docker tag almanac:next almanac:local
mv web/out local/backup/web-out-before-<word> && mv web/out.new web/out     # built elsewhere, changed in one step
```

## Restart: by the owner
Recreate `almanac-prepare almanac-page almanac-runner almanac-worker`; `almanac-db` only if its own settings changed. Give the exact command, and say what stops meanwhile. Do not work around a
password or a secrets manager. Immich is not restarted.

## After, reading only
- `docker logs almanac-prepare` names the migrations; page, runner and worker are "Up" and stay so; no `Traceback` in their logs.
- The page answers: `/signin` 200, `/api/state` 401 without a session.
- **Look at what it did to the data**, not only whether it runs: new rows in `heard`, `written`, `change`, `job`. Does what Immich has match what was written? A wrong
  conclusion about people's photos shows here and in no log.

## Back
Tag the old image `almanac:local`, put the old pages back, `git checkout` the commit before, restart. Migrations stay unless one is the trouble: a new column does not disturb older code.
Restoring the dump loses what people did since, so ask.

## Commit and push, only when asked
`git add` what belongs to it, then `deploy/check-private.sh`; a hit means fix it, not skip it. The message says what people can do now, and what an update needs. What is pushed is seen by everybody
at once and stays in the history.
