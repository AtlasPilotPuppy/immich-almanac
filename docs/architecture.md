# Architecture

```
Immich Postgres --read only--> page, runner        --> almanac schema <-- worker (container, holds the keys)
Immich thumbnails --read only-->   |      ^                                 |            |
local tagger (Immich's CLIP) ------+      | decisions                       v            v
open map data ---------------------+      web page (own login)         model providers   Immich REST API (albums)
```

## Two processes, split by what they may touch

| Process | Reads | Never has |
|---|---|---|
| page (`serve`), runner (`watch`, `build`) | Immich's database through `almanac_ro`, thumbnails, map data | provider keys. The page seals the Immich keys people add, so it knows the secret that opens them |
| `work` | the `almanac` schema through `almanac_app`, contact sheets | Immich's tables or photo folders |

The page only writes decisions. The worker acts on them, and checks each one again first.

**One stack** (`deploy/compose.yml`): Almanac's own Postgres (`almanac-db`, never reachable from outside), `almanac-prepare` (migrations), `almanac-page`, `almanac-runner`, `almanac-worker` and `almanac-backup` (every night,
the dump is restored once to prove it works, 14 are kept). All start by themselves after a reboot. The queue is the table `almanac.job`: a job whose worker dies is taken by the next one.
Two exceptions to the table above, both off by default: with `db_write` the runner writes names, tags and stars through `almanac_rw` where somebody's key is missing
(`source/direct.py`), and with `map_url` the page's server asks an online service for the background of maps (`web/tiles.py`).

**As a part of Immich's stack** (`deploy/with-immich.yml`): three lines of `include` in Immich's own `docker-compose.yml`. The programs wait for the tables they need
instead of Docker waiting for them, so a trouble in Almanac does not hold up Immich's start. The compose files and `.env` are copies beside Immich's own, so that it starts without this folder too; every variable they ask for must have a value, also when a secret is missing. The wrong stack name or volume would mean an empty database: moving there means copying the volume once.
Immich makes its list of place names (`geodata_places`) anew now and then, and the right to read it is lost each time. Then only "near" names are missing, until the grant for it in `deploy/roles.sql` is given again.

## Components

| Component | Code (`prototype/almanac`) | State |
|---|---|---|
| Immich source, REST client | `source` | built |
| Store, queue, ledger and budget | `store`, `jobs`, `ledger` | built |
| Who shares a pool of photos | `groups` | built, [decision 0005](decisions/0005-shared-pools.md) |
| Library check | `health` | built |
| Profile: hobbies, own names, household, models, consent | `profile`, `taxonomy` | built |
| Moments, trips, big days near home | `moments`, `pipeline` | built |
| One person in several libraries; a page about each | `people`, `person` | built |
| Place layer from open data | `places` | built |
| Detection: one question, several models | `detect`, `models` | built |
| Trip albums | `publish/albums` | built, probed on Immich 4.0.0 |
| Who gets an album, guests, mail | `readers`, `guests`, `mail` | built, links and rights probed on Immich 4.0.0 |
| Photos added to an album later | `late` | built |
| Map, and who was where when | `where`, `web/tiles` | built |
| Web page | `web` | built |
| Stacks, scores as stars and tags | `similarity`, `quality`, `publish` | built, for whoever switches it on |
| Archiving rejects, videos, recaps | | not built, see `pipeline/` |

## Steps for a user

1. **Library check** (free): places, cameras, names by year, and what to improve first.
2. **About you:** hobbies, own activities and tags, who lives with you (guessed, then confirmed), model choice, consent. The page says what is missing.
3. **Build** (free): moments, trips, and contact sheets for as many moments as the budget covers, trips first.
4. **Quick look:** the person sees each sheet exactly as it would be sent, and allows or holds it.
5. **Detection** by the worker. Titles and descriptions are made from facts and answers whenever they are shown.
6. **Trips:** edit the words, approve, and the worker makes an album shared with the whole group.

Stages communicate only through the database, so each can be rerun or rewritten alone.

## Models and providers

Everything is in the settings file (`deploy/almanac.example.toml`): providers that speak the OpenAI chat
format, models with prices, and routes a user can choose from.

| Route `how` | Asks |
|---|---|
| `vote` | every model; two must agree |
| `cascade` | the next model only when the last one was unsure |
| `first` | the next model only when the last one failed |

A router service is a provider like any other: give it its highest price, and the price it reports is what gets booked.

## Rules every component keeps

- Never read originals, except for the print check. Never delete a photo.
- Never overwrite a rating, stack, name, album or date a person set.
- Every write to Immich is in the ledger before it happens and can be undone.
- A short transaction per logical change: Immich's sync can skip rows from long transactions.
- A missing or corrupt file is skipped, never fatal.

## Failure and resume

Jobs are idempotent by `(kind, key)` and leased. A killed worker's lease expires and another
picks the job up; after five attempts it is marked `dead` for a person to look at. Model calls are
cached by content hash, so a rerun does not pay twice. A call whose billing outcome is unknown
keeps its cost reservation. A spent budget or a missing key leaves the job waiting without using up attempts.

## Prototype to production

Python now, with the web pages in `web/` (Next.js, plain files); Rust workers later. Shared and language-neutral: SQL migrations,
JSON schemas, the activity lists and prompts under `contracts/`, and the JSON the page
exchanges with the server. A Rust stage replaces a Python one when it gives the same results on the same examples (fixtures, still to be made). Because stages
meet only in the database, they can move one at a time.

### What Rust would gain, and what it would not

Measured by looking every 4 ms at what the runner is doing when one new photo came to a large library that is sorted already, as it is most of the time. The first
look after a start does more: it loads place names and looks for every picture file once. That is left out here.

| Part | Share | Would Rust help? |
|---|---|---|
| Waiting for the databases, and taking in what they answer | close to a half | little: the queries stay the same, only taking in many rows gets quicker |
| Python's own work: rows, times, places, choosing photos | close to a half | yes, this is the part a port is for |
| numpy | a tenth | hardly, it is compiled already |

So such a look could become up to twice as fast. It runs beside everything else, once an hour, and nobody waits for it. The pages would gain nothing: they wait for
queries, and most answers are kept. A run waits for the models. No single line is left that stands out, so there is no small core worth taking out either. What did pay
was to do less: a look at one new photo takes a fifth of the time it did before each group knew what it depends on.
The first candidates for Rust are `moments/` and `choose.py`, once libraries of a million photos make them hurt.

## Speed

- **The page** answers with Starlette and uvicorn, each question with a database connection of its own from a pool (psycopg_pool, `almanac/lines.py`). Who only
  looks never waits for who changes something, and within one answer the same query is asked once.
- **Answers are kept** until something they depend on changes (Postgres counts the changes of each table), and are made when the page starts, not when the
  first person opens it. The browser gets an `ETag` for them; files of the pages with a hash in their name are kept for a year, pictures for five minutes and only for the login they were made for.
- **The pages are compiled** (`next build`) to plain files, all of them prerendered. Next's own caches on a server (ISR, partial prerendering) do not apply: there is no
  Next server, and what is on a page differs for each person. SWR shows what is known at once and asks again behind it.
- **What a person changes shows at once**, and is saved behind it; if that fails, it comes back with a word why.
- **Lists come a page at a time**: 24 trips or captions, the next ones when somebody comes near the end. One trip is worked out alone, not found in the list of all. What stands further
  down on a page, and the scripts that draw charts and maps, are fetched when they are needed (`next/dynamic`). Tiles get a picture of 720 pixels (`web/small.py`).
- **A look first asks what changed**, with one question for everybody (`states`, `album_states`), and compares it with what each group was sorted from
  (`watch.Now`). Then it does only the libraries, trips and shared albums that this photo, name or answer can change. With nothing new it writes nothing. What
  such a question cannot see, a file that went away for example, is found by a sort of everything once a night, which also shows that nothing was missed: it should
  find nothing to write.
- **A sort reads each thing once** (`ImmichDB.once`), fetches the labels of many occasions together, takes vectors as blocks of numbers, and writes only
  the rows that differ. A look that finds three new photos writes a few rows, not the whole library. Which picture files can be opened is remembered for a day
  (`sheets.Files`); those that could not are looked for each time.
- **Contact sheets** are files named after the moment and their hash (`almanac.sheets.keep`, `kept`), so none ever takes the place of another. `pipeline.mend` draws again what is gone or wrong: every ten minutes, and before anything is written. Give each database a `data_dir` of its own all the same, also a copy for tests.
- **Nothing is held for later.** A sort keeps whole libraries in memory, about 400 MB for a hundred thousand photos. The runner lets go of them two minutes after it
  last needed one, the page half an hour after the last visitor (`Pipeline.rest`), and the memory goes back to the server. Reading one again takes a few seconds.
- **Idle workers do not ask.** One of them looks for work every three seconds, for all kinds of jobs at once, and wakes the others when there is some (`worker.Door`).
- **Indexes** are added where something is asked often and read from start to end: see `0055_quicker`. Never in Immich's tables: its check of its own schema would
  report them, and it has those that are needed.
- **Almanac's Postgres** is told in `deploy/compose.yml` that it runs on an SSD and how much memory it may use.

## Resource limits

CPU inference only by default. Heavy runs take a CPU cap and low priority so Immich stays
responsive.

## Runs, and by itself

`python -m almanac watch` is the runner and `python -m almanac work` the worker that holds the keys. They do what an admin starts on the page: a
[run](console.md) with a period, people, steps and a limit in USD. The runner also looks for changes in Immich every hour (`look_every`, 15 minutes
to a day) and sorts what changed, which is free and needs nothing switched on. If an admin allows it, it starts runs of its own once enough new photos
have come together, at most every 12 hours (`every_hours`) and within a limit for a month. Those score and label; whether they also write is a
setting of its own (`write_every`), see [the console](console.md#cheap-steps-often-dear-steps-seldom). Between two steps it checks again that what waits is still shared and not held back, and chooses albums anew when scores are
in. What an admin sets for everybody stands over the settings file, and what a person chose for themselves over that; a no to the cloud always
holds. Albums stay proposals until a person makes them.
