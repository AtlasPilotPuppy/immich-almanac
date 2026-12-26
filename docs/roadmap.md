# Roadmap

Each phase is implemented from the specs named. How far back it goes is a setting: "Start with photos from" on the Settings page.

| Phase | Build | Specs | Exit criteria |
|---|---|---|---|
| 1. Gold set | Labelling tool: stack boundaries, junk, moment boundaries, favourites | eval/README.md | about 2,000 images labelled across years and users |
| 2. Stacks | Features, PDQ, stacking; SQL and API publishers with their own role; undo | similarity-and-stacking, quality-gate | precision >= 0.98; second run is a no-op; undo restores; web and mobile checked |
| 3. Moments and ratings (trips and activities built, being tried on one library) | Moments, trips, two-layer activities (R1), inferred location, provisional stars, proposed-archive album | requirements, moments-and-trips, people-and-place-index, ratings | boundary F1 >= 0.8; one user live, then all |
| 3b. Shared trips | Sign in with Immich, matching, asking, picking, albums from several people | shared-trips | nothing shown from anybody who has not joined; one real trip shared by three people |
| 4. Cloud tiers | Probe, bake-off, T1 and T2, sensitivity gate | cloud-tiers, security-privacy | spend within projection; no call for a refused user |
| 5. Highlights and recaps | T3, T4, ranking, recap albums, replays | highlights-and-recaps | one trip, year and person recap approved |
| 6. Print and frame | Original checks, selection | print-and-frame | a print set of about 100 approved |
| 6b. Creations | Trip and people albums, photo books, yearbooks, calendars; draft, edit, export (R2). Needs the web UI | requirements | one trip book and one calendar approved and printed |
| 7. History correction | Detect, propose, confirm, write. Move earlier if digitized sets are large | history-correction | proposals match a hand-dated sample |
| 8. Production (the admin console is built in the prototype: see [console](console.md)) | Rust workers, Node web UI (activity editor, creation permissions), watch new uploads, packaging | architecture | matches fixtures; clean install |

Videos join moments by time and place from Phase 3; video analysis comes after Phase 6.

## Before Phase 2 publishes to a live server
- Check SQL-written stacks, albums, ratings and memories in the web and mobile apps.
- Test restore of a backup that contains the `almanac` schema.
- Check the Immich roadmap: automatic burst stacking and smart memories are listed there.
