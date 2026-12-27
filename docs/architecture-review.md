# Architecture review, before the first paid run

State of 2026-12-25. What exists, what is stored, what is sent, and where the approach is weak.
Rules and components: [architecture](architecture.md). The flow as it is now: [walkthrough](walkthrough.md).

## Flow

```mermaid
flowchart TD
  I[(Immich database, read only)] --> H[1 Library check]
  I --> M[2 Moments: pauses and scene changes, per person]
  L[Immich's CLIP vectors] --> F[Privacy filter and tag hints] --> M
  G[Open map data] --> M
  M --> T[3 Trips: nights away from home or a day far out, joined across the group]
  T --> S[4 Contact sheets: up to 12 tiles of 250 px, trips first]
  S --> Q{5 Quick look: a person allows or holds each sheet}
  Q -->|allowed| W[6 Worker: up to 3 small models, two must agree]
  W --> A[(answers)]
  A --> N[7 Title and description, built by rules]
  T --> N --> P{8 A person edits and approves}
  P --> B[9 Worker: shared album through Immich's API]
```

Only stage 6 costs money or leaves the server. Only stage 9 writes to Immich.

## What we store (`almanac` schema)

| Table | One row per | Holds | Written by |
|---|---|---|---|
| `user_setting` | person | consent; hobbies, own names, household, relationships, model route, place level | page |
| `moment` | occasion | owner, start, end; context (date, towns, nearby places, tag hints, rounded coordinates); hash of the sheet; go-ahead and the hash it covers | build, page |
| `moment_asset` | photo in a moment | order; why it was left out, what it resembles, score | build |
| `refused_asset` | photo in a set that was kept here | owner | page |
| `reviewed_asset` | held-back photo a person decided on | fine, or stays private | page |
| `answer` | moment and source | the model's or the person's labels | worker |
| `trip` | trip of a group | members, days, facts (stops, companions, counts); typed title and text; status | build, page |
| `trip_asset`, `trip_moment` | photo or moment in a trip | order | build |
| `job` | task | type, payload, state, attempts, lease, last error | page, worker |
| `model_call` | paid request | model, tokens, cost, reply; not the prompt or the image | worker |
| `run`, `change` | write to Immich | what was made, for undo | worker |

On disk: contact sheets, the library check result, text vectors. No photo, face vector or key is copied.
Everything except decisions, answers and the ledger can be rebuilt from Immich.

## What we send

One request per moment and model. Example with invented data; the option lists are shortened:

```
A contact sheet of photos taken on one occasion.
Taken: Saturday, July, from 09:00, over 85 minutes; 23 photos.
Place: Exampleville, Norway
Local image tagger, match strength: hiking 0.31; viewpoints 0.28; camping 0.11
Public map, may be unrelated to the photos: 0.4 km from waterfall "Example Falls"; 1.2 km from small airfield "Example Strip".
Coordinates: 61.12, 7.34.
activity: What are the people doing, or what is being visited, in these photos taken on one occasion? At most three,
  the most specific first. Only what is clearly shown. Options: (158)
scene: Which settings are clearly shown? Options: (35)
subject: What are the main subjects? Options: (23)
light: Which light or weather conditions are clearly visible? Options: (11)
matters: How much would the owner want to look back on this occasion in years to come? Options: (3)
Reply with JSON matching this schema: ...
+ one JPEG contact sheet
```

- Sent: the sheet, weekday, month and hour (not the year), place at the level the person chose, tag hints, names of
  activities they added.
- Not sent: originals, file names, names of people, account details, coordinates of places visited often (homes) or
  what the map shows near them.
- Reply: only ids from the lists, checked against the schema. No free text.

## The privacy filter

Runs on the server, on the CLIP vectors Immich already has. Each photo is compared with 10 private descriptions
(undressed, in the bath, underwear, breastfeeding, birth or hospital, wound, identity papers, bank or tax, medical
papers, private chat) and 19 ordinary ones. If the private ones together get more than 30%, the photo is held back. A
photo without a vector is held back too.

**Why it catches too much.** It must divide every photo among those 29 descriptions. Whatever the ordinary list has no
words for, such as a cockpit, a snowy slope, a dressed baby or a map on a phone, drifts to the private side. 21 more
everyday descriptions would halve what it holds back. We have not loosened it on
our own guess: that second score only sorts the review, likely mistakes first.

**What it cannot do.** It misses some private photos. The quick look stays the real safeguard.

**Screenshots and documents** are not memories, so they are always left out and need no review: a file named as a
screenshot; a picture that looks like a screen, has readable text and no camera details; a photo that looks like paper or a
screen and has at least 100 characters of text; and what the privacy filter surely takes for papers or a chat. Only the amount
of text Immich read is used, never the text. A person can put one back from its own pile.

**Review by a person** (page, "Held back"): photos of trip days only, in piles by what they resemble. "Fine" returns a photo
to its moment and album, and the moment needs a new quick look. "Stays private" is final. Undecided stays held back.
Decisions are kept per photo (`reviewed_asset`) and survive a rebuild.

Anyone in a partner pool can decide about the pool's photos, if their owner agreed to cloud detection. A decision cannot yet be
taken back on the page.

**Open:** whether only the owner should be able to release a photo; adopt the longer list once a reviewed sample shows it lets nothing private through, or set how strict it is per
description. Nudity and children bathing deserve a stricter limit than chats and receipts.

## Gaps, as they were before the first run

Since closed: 2, 5 to 10 and 12 to 14, and 1 in part. Open: 3, 4, 11, 15 and 17. Kept because the reasons still explain the design.

### Settle before paying, because changing them later means paying again
1. **The request does not ask for everything we will want.** No sentence saying what happened, and no choice of the best
   tiles. Storylines, highlights and covers would need the photos sent again. Add `caption` and `best` (tile numbers).
2. **The prompt is in the wrong order for caching.** The fixed lists are most of the tokens but follow the text that
   changes, so providers cannot reuse them, against our own rule in [cloud tiers](pipeline/cloud-tiers.md). Fixed part first.
3. **The privacy filter over-holds**, and what it holds is also missing from albums. Now visible, and a person can
   release photos (see above). Still open is how strict it should be.
4. **The prompt lives in Python code.** There are no fixtures, and `contracts/schemas`
   describe older shapes. The Rust port needs these, and answers should record the prompt version they came from.

### Approach
5. **Agreement is counted on the exact activity only.** Three models saying skydiving, paragliding and hang gliding give
   no answer, although all three agree on air sports. Fall back to the group. Can be applied to stored answers.
6. **Four of five answers are stored and not used.** Scene, subject, light and importance appear nowhere yet.
7. **A person cannot correct a moment in the new page**, only a trip's words. The bake-off's review page can. Corrections
   are the only real measure of quality, and most labels so far began as the models' own suggestions.
8. **Only trips become albums.** Life near home, such as birthdays, weddings and visits, has moments but no result.
9. **An album holds every photo that is not a near-duplicate.** Long trips become too large to enjoy. Needs a highlights
   cut, chapters, or both. Quality scoring is still a stub.
10. **Trips need locations.** Badly located periods lose trips. Inferring places from a partner's photos is specified, not built.
11. **Videos are ignored.**

### System
12. **One database or two?** [0001](decisions/0001-own-schema.md) puts our schema inside Immich's database. No query joins
    the two, so a separate database would work and keep our writes, migrations and failures away from Immich. Cost: our own backup.
13. **Nothing runs by itself.** New uploads need a full rebuild (a button on the page, under a minute), and photos arriving after a trip is decided never join its album.
14. **The page serves one person per process**, which also blocks [shared trips](pipeline/shared-trips.md), with a secret address instead of a login. Job counts, spending and the
    last error on it cover everybody.
15. **No clean-up.** Withdrawing consent stops sending but keeps answers, stored replies and contact sheets.
16. **Sending and album making depend on an open page**, because only the host process can see who shares with whom.
17. **No measure of success over time:** share of proposals approved, titles edited, sets held back, cost per approved album.

## Suggested order
Before the run: 1, 2, 3, 4. With the stored answers, right after: 5, 6, 7. Before other people use it: 12, 14, 15.
Then 9, 8, 13, 10. The rest as the roadmap reaches it.
