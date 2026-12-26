# Architecture

```
Immich Postgres --read only--> build, serve (host) --> almanac schema <-- worker (container, holds the keys)
Immich thumbnails --read only-->   |      ^                                 |            |
local tagger (Immich's CLIP) ------+      | decisions                       v            v
open map data ---------------------+      web page (one person)        model providers   Immich REST API (albums)
```

## Two processes, split by what they may touch

| Process | Reads | Never has |
|---|---|---|
| `build`, `serve` | Immich's database through `almanac_ro`, thumbnails, map data | provider or Immich keys |
| `work` | the `almanac` schema through `almanac_app`, contact sheets | Immich's tables or photo folders |

The page only writes decisions. The worker acts on them, and checks each one again first.

## Components

| Component | Code (`prototype/almanac`) | State |
|---|---|---|
| Immich source, REST client | `source` | built |
| Store, queue, ledger and budget | `store`, `jobs`, `ledger` | built |
| Who shares a pool of photos | `groups` | built, [decision 0005](decisions/0005-shared-pools.md) |
| Library check | `health` | built |
| Profile: hobbies, own names, household, models, consent | `profile`, `taxonomy` | built |
| Moments and trips | `moments`, `pipeline` | built |
| Place layer from open data | `places` | built |
| Detection: one question, several models | `detect`, `models` | built; checked live only through `eval/benchkit` so far |
| Trip albums | `publish/albums` | built, probed on Immich 4.0.0 |
| Web page | `web` | built, for one person on the same machine |
| Stacks, ratings, archive | `publish`, `similarity`, `quality` | dry run or stub, see `pipeline/` |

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

Python now; Rust workers and a Node web UI later. Shared and language-neutral: SQL migrations,
JSON schemas, the activity lists, prompts and golden fixtures under `contracts/`, and the JSON the page
exchanges with the server. A Rust stage replaces a Python one when it reproduces the fixtures. Because stages
meet only in the database, they can move one at a time.

## Resource limits

CPU inference only by default. Heavy runs take a CPU cap and low priority so Immich stays
responsive.

## By itself

`python -m almanac watch` keeps everything up to date, `python -m almanac work` holds the keys. Together they are the whole pipeline:

1. **Look** (every 6, 12 or 24 hours, chosen on the page): did photos, faces, names or shares in Immich change for anybody who is set up, or for
   everybody if an admin said so? If not, nothing runs.
2. **Build** what changed, free: moments, stacks, trips, days, and the knowledge graph for whoever ticked it.
3. **Score** new trip photos, one of each view, of people who said so in "About you", or of all who did not say no if an admin switched it on. It waits
   until enough have come together. Each photo is asked about once, so a round costs only what is new, and never more than the budget: [costs](costs.md). For a trip that is there already: a button on the Trips page, with the number and the price.
4. **Choose** albums and prints again once scores are in. A person's own choices stand.
5. **Propose.** An album is made only after a person's yes.

While photos wait, `watch` or the open page looks every minute whether they are still shared, not held back, and the yes still holds; the worker sends
nothing without such a look in the last ten minutes. Contact sheets (labels, captions) still need a quick look by a person. Not built yet: memories and
recaps, see [highlights](pipeline/highlights-and-recaps.md).
