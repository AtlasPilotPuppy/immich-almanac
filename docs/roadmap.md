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

## Later: better live feedback during a run
- A step says "Not started yet" while its photos are still being prepared, although answers and costs already come in: `laid` is set
  only when all are prepared (`work._send`), and the page goes by it (`web/components/run.tsx`). Show "Preparing and sending" as soon
  as the step has jobs.
- Numbers from the first second: done of how many (the total is known from the exact price), what is in progress, what failed.
- Spent so far next to what the step was estimated to cost, for each step.
- Where it is: whose library, which trip, and which model is asked; photos a minute and the time left.
- Say beforehand which steps will wait for a person (contact sheets under Quick look).

## Later: take back "stays here"
- A list of the contact sheets kept here, with "Allow again" for one, a whole trip or all. Today the page cannot undo it: a kept sheet
  leaves Quick look, and its photos stay in `refused_asset` for every later run.
- Undo right after pressing the button, and who kept a sheet and when (neither is stored now).
- The same for single photos: those held back by the filter, by a person, or kept with a sheet, in one place, with the reason.
- Allowing again asks for the usual look first, unless the run needs none. Take back the entries in `refused_asset` only where no other
  kept sheet has the same photo.

## Later: the knowledge graph as a stage of a run
- Show it as a step of its own under "What does a run do?" and in the running card, when somebody in the run has it switched on:
  what it links (towns, people, dishes, customs, festivals, activities), that it is free and stays on the server, and what a
  caption writer is told of it (only that somebody was in a town before).
- Do it between Label and Write. Now it is brought up to date while sorting (`Pipeline.build`), before the run has its new labels, so
  the captions of a run never profit from that run's labels.
- Afterwards say what is new: so many occasions linked, new towns, people and festivals. Where it is off, one line on how to switch it on.

## Later: photos of which Immich has lost the file
- A check, before a run, of how many previews and originals are missing on disk, with a list and how to make the previews again.
- Leave a photo without any file out of albums and off contact sheets. `sheets.sheet` skips an unreadable tile without saying so, which
  shifts the numbers of those after it, so a model's "best tile" can point at the wrong photo.
- One trip that fails should not pause the whole run: go on with the others and name it at the end.
- Say errors in plain words on the page, with what to do.

## Later: look into an earlier run
- A click on a row under "Earlier runs" opens that run with an address of its own (`/runs/<id>`): the card as it was while it ran, with
  every step, its numbers, cost against the estimate, time taken, the price that was agreed to, who was told what, and pauses with their reason.
- Each step links to its own results of that run: photos scored (with score and which model), contact sheets labelled (with the labels),
  texts written (with the prompt's facts and what the judge flagged). From each result a link to its trip.
- Failures and stand-ins by name: what failed and why, and which sheets one provider refused so that another model labelled them. The
  table says 0 failed although some were refused; the reason of a refusal is not stored yet (`models/__init__.py`, `RequestRejected`).
- `job.work_id` and `model_call.work_id` already tie jobs and calls to a run; an answer, score or text needs the same, as a later run
  can replace it.
- Times follow the browser's time zone (`web/lib/format.ts`), and some browsers always say UTC: name the zone, or make it a setting.

## Before Phase 2 publishes to a live server
- Check SQL-written stacks, albums, ratings and memories in the web and mobile apps.
- Test restore of a backup that contains the `almanac` schema.
- Check the Immich roadmap: automatic burst stacking and smart memories are listed there.
