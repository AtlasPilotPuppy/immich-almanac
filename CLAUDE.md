# Almanac

An add-on for Immich that turns every account's photos into trips, albums, captions and prints: free work on the server first, then a
few paid model calls on contact sheets, then a person says yes. It keeps up by itself as photos arrive. Used by a family, installed by strangers.

## Never
- **Never write to a live Immich or a live Almanac database**, and never develop or test against one. Look only with
  `PGOPTIONS='-c default_transaction_read_only=on'`. Tests and probes run in `deploy/testbed`. On a live server the owner runs what changes something.
- **Never delete a photo**, and never ask for or accept `asset.delete`. Never overwrite a rating, name, caption, stack, album or date a person set.
- **Never spend money unasked.** Runs are started by a person who has seen the price, or by the automatic setting they switched on.
- **Never commit private data.** The repository is public: no real names, places, photos, hostnames, host paths, ids or library numbers, in code,
  tests, docs or commit messages. Notes on an installation go into `local/`. Run `deploy/check-private.sh` before every commit.
- **Never print secrets**: DSNs, `local/*.env`, `docker inspect` or `docker compose config` of running containers, the page's address with its token.
- Never change Immich's own tables, not even an index: its check of its schema reports it.

## Where things are
| Path | What |
|---|---|
| `prototype/almanac/pipeline.py` | the stages: moments, trips, sheets, what a page shows of a trip |
| `.../watch.py`, `work.py` | the **runner**: looks every minute, sorts, plans runs. Reads Immich, has no keys |
| `.../worker.py` | the **worker**: the only one with keys. Calls models, writes to Immich. Cannot see Immich's tables |
| `.../web/` | the **page**: `app.py` HTTP, `access.py` sign-in, `__init__.py` what is asked and answered, `admin.py` the whole server |
| `.../moments/`, `choose.py`, `worth.py` | what is a trip; what goes into its album and into print |
| `.../quality/`, `detect.py`, `compose.py`, `captions.py`, `judge.py` | scores, labels, captions and their check |
| `.../publish/`, `heard.py` | writing to Immich; learning from what people change there |
| `.../people.py`, `tagged.py`, `guests.py`, `readers.py`, `lend.py` | who is who, who gets an album, whose photos may be used |
| `.../source/db.py`, `api.py`, `direct.py` | Immich: read by SQL, write by REST, write by SQL (`db_write` only) |
| `.../models/`, `ledger/`, `credits.py` | the one way to a model: consent, cache, budget, who pays |
| `contracts/` | migrations, prompts, thresholds, lists of activities and festivals: shared with a later Rust port |
| `web/` | the pages: Next.js as plain files, shadcn/ui, Recharts, SWR |
| `deploy/`, `deploy/testbed/` | compose files, database roles; the throwaway Immich and the probes |
| `docs/` | see the next table |

## Which doc to read
Read the one for your part, not all of them. The code wins over a spec that says less; then fix the spec.

| You work on | Read |
|---|---|
| anything for the first time | `docs/architecture.md`, then `docs/walkthrough.md`: one photo from Immich to its caption |
| tables, queries | `docs/data-model.md`; skill `almanac-schema` |
| a page, a setting, a run, credits | `docs/console.md`; skill `almanac-web` |
| moments, trips, big days | `docs/pipeline/moments-and-trips.md`; several people on one trip: `shared-trips.md`, `docs/decisions/0005-shared-pools.md` |
| stacks; scores and worth; stars; print picks | `docs/pipeline/`: `similarity-and-stacking.md`, `quality-gate.md`, `ratings.md`, `print-and-frame.md` |
| people and places, the knowledge graph | `docs/pipeline/people-and-place-index.md`, `docs/research/knowledge-graphs.md` |
| what makes a photo good, and what can be measured | `docs/research/photo-judging.md`, `quality-signals.md` |
| captions, voices, the judge | `docs/pipeline/captions.md` |
| which model does what, prices, batches | `docs/pipeline/cloud-tiers.md`, `docs/costs.md`, `docs/benchmark.md`, `docs/decisions/0003-provider-neutral-models.md`, `0004-models-per-task.md`; providers: `docs/research/{fireworks,decision-models,model-selection}.md` |
| reading or writing Immich | `docs/research/immich-api.md`, `immich-capabilities.md`, `docs/decisions/0002-two-write-backends.md`; skill `almanac-immich` |
| guests, albums for everybody, the map | `docs/plan-sharing-and-map.md` |
| what may be seen, sent or stored | `docs/security-privacy.md` |
| install, update, proxy, Podman | `docs/install.md`; skill `almanac-deploy` |
| setup, tests, probes | `docs/development.md`; skill `almanac-test` |
| something others may have built already | `docs/research/prior-art.md`, `immich-power-tools.md`; mind the licences |
| what is open or was put off | `docs/roadmap.md`, `docs/requirements.md` |

Not built yet, only specs: `highlights-and-recaps.md`, `history-correction.md`. Kept as history: `docs/architecture-review.md` (before the first paid run), `docs/decisions/0001-own-schema.md` (replaced).

## Architecture to keep
```
Immich's Postgres --reads--> runner, page --> schema almanac <-- worker --> model providers, Immich's REST API
```
- **Three processes, split by what they may touch.** The page writes down what people decide, the runner sorts and plans, the worker acts and checks again first. Do not
  give one what belongs to another: no provider keys in page or runner, no tables of Immich in the worker. Exceptions are settings that are off by default (`db_write`, `map_url`).
- **They meet only in Almanac's own Postgres**: jobs in `job`, writes to Immich in `change` and `written`, paid calls in `model_call`. No calls between them, no second queue,
  no Redis. A stage reads and writes tables, so it can run again, or be written anew, alone.
- **Cheap before dear**: free local work, one best photo of a stack, small sheets, small models, and the large model only for special trips. A new step says where it stands in that order.
- **What Python and a later Rust share is in `contracts/`**: migrations, prompts, thresholds. Do not bury a threshold or a prompt in code.
- The pages are plain files made by `next build`; there is no Next server, so no ISR, server actions or route handlers. Everything alive comes from `/api` through SWR.
- A decision that changes one of these gets a short file in `docs/decisions/`.

## Keeping it quick
The reasons and what was measured: "Speed" and "What Rust would gain" in `docs/architecture.md`. Use what is there before you build something:

| Need | Use |
|---|---|
| a database connection in the page | the pool, `lines.py` (`Lines`); never one opened by hand for a request |
| the same rows twice in one sort or answer | `ImmichDB.once()` and `kept()` in `source/db.py`, `Kept` in `lines.py` |
| to know whether anything changed | `states()`, `album_states()` and `watch.Now`: one question for everybody, then only the groups it touches |
| an answer that is slow and often asked | its name in `SLOW` (`web/__init__.py`); it is kept until a table changes |
| a long list | a page at a time: `Site.listed` on the server, `usePages` and `More` in `web/` |
| small pictures, contact sheets, "can this file be opened" | `web/small.py`; `sheets.keep` and `kept`; `sheets.Files` |
| more work at once | more jobs in `job`; idle workers wait at `worker.Door` instead of each asking |

- **Ask once for many** (`= ANY(%s)`), never once for each photo. **Write only rows that differ**: a second sort of the same photos writes nothing.
- One new photo costs its own trip, not the library. A sort of everything happens once a night, or after `RULES` was raised.
- **Idle means idle**: no short polling, and what a sort read is let go of afterwards (`Pipeline.rest`). Whole libraries stay in memory for minutes, not for good.
- An index in `almanac` for what is asked often. Never one in Immich's tables.
- In `web/`: charts, maps and what is further down come with `next/dynamic`; a change shows at once and is saved behind it.
- **Measure before and after**, on the test copy with as many photos as a real library: time, rows written (`pg_stat_user_tables`), `EXPLAIN (ANALYZE, BUFFERS)`, and that the result is the same.
  Say in the commit message what it gained. No gain worth it: leave the simpler code.

## Where it runs
A running Almanac is a built image of a commit (`deploy/image.sh`), with its settings and data elsewhere. Nothing is mounted from this folder, so a change here is not live
until its owner switches to a new image: skill `almanac-deploy`. What is particular to the installation on this machine is in a file that is never committed; read it
before you touch or explain what runs: @local/deployment.md

## How to work here
1. Read the doc of the part first. If code and doc disagree, say so and fix one of them.
2. Look for what exists: a standard library or component before writing one, an index or one better query before a cache.
3. Test on what can go wrong: twice in a row, cut off halfway, two people at once, a photo that is gone.
4. Anything that relies on how Immich behaves is **probed on a real one** in the testbed. Its docs and a stand-in in a test do not show races.
5. Update the docs in the same change. Commit and push only when asked.

Skills in `.claude/skills` hold the steps: `almanac-test`, `almanac-immich`, `almanac-schema`, `almanac-web`, `almanac-models`, `almanac-deploy`,
`almanac-diagnose`. Read the one that fits before you start.

```sh
uv sync --all-packages                       # the Python environment, in .venv; never pip or venv by hand
deploy/testbed/suite.sh                      # everything, in parallel, about 90 s
deploy/testbed/suite.sh prototype/tests/test_heard.py
(cd web && npx tsc --noEmit && npx eslint app components lib && npm run build)   # not beside the suite: too much for one machine
```

## Rules that are easy to break
- **Consent.** Every model call goes through `models.Gateway`, which checks the consent of everybody whose data it carries, the cache and the budget. A
  person's no beats every admin setting. The only other way out is `eval/benchkit`, for public photos and moments approved on its page.
- **What may leave the server:** small contact sheets without metadata; facts and first names as far as the settings allow. Coordinates never go to a public
  service, mail addresses never to a model. Screenshots, documents and likely private photos are held back until a person lets them through.
- **Whose photos.** A trip pools only photos its members can see anyway or have agreed to share. Everything a page shows passes the eyes of the one who
  looks (`viewer`): use `visible_to`, `opens` and the `Site` of that user, never a bare id from the request.
- **What Immich says is not yet what a person wants.** It handles writes later and in parallel, and can lose tags. A change counts as a person's only
  if our own write was seen there first (`heard.py`).
- **A person's word wins**, over models and over what is worked out: `typed`, `photo_mark`, `answer.source='person'`. It survives every new sort.
- **Undo.** What is written to Immich is recorded before it happens and can be taken back.
- **Sorting must be repeatable:** the same photos give the same ids and the same result, and a second sort writes only rows that differ. If the result should
  change for photos already sorted, raise `RULES` in `watch.py`. If something new decides a result, a setting or a table, it belongs into `watch.Now` too, or
  it is seen only at night.
- **Names people gave** to albums are context for writers, never the truth to measure models by.
- **Settings** are a file (`config.py`), then what an admin chose on the page (`instance.py`), then a person's own. What suits one family is a setting with a
  careful default, not a constant.

## Style
- Plain words, in code, comments and on the page: "album", "look again", not "entity", "reconcile". Docstrings say what for and why; comments only what the code cannot say.
- Python 3.12, type hints, small functions, lines up to about 200 characters, SQL written out. Test names are sentences: `test_what_the_owner_takes_out_stays_out`.
- Pages work on a phone, in dark mode and with the keyboard. Errors tell people what to do. Never show an id, a table or a model's name where a word will do.
- Code from MIT, BSD or Apache projects may be used with credit in `NOTICE.md`. GPL and AGPL, Immich included: ideas only.
