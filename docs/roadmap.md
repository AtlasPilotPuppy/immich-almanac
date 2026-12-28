# Roadmap

Each phase is implemented from the specs named. How far back it goes is a setting: "Start with photos from" on the Settings page.

| Phase | Build | Specs | Exit criteria |
|---|---|---|---|
| 1. Gold set | Labelling tool: stack boundaries, junk, moment boundaries, favourites | eval/README.md | about 2,000 images labelled across years and users |
| 2. Stacks | Features, PDQ, stacking; SQL and API publishers with their own role; undo | similarity-and-stacking, quality-gate | precision >= 0.98; second run is a no-op; undo restores; web and mobile checked |
| 3. Moments and ratings (trips and activities built, being tried on one library) | Moments, trips, two-layer activities (R1), inferred location, provisional stars, proposed-archive album | requirements, moments-and-trips, people-and-place-index, ratings | boundary F1 >= 0.8; one user live, then all |
| 3b. Shared trips | Sign in with Immich, matching, asking, picking, albums from several people | shared-trips | nothing shown from anybody who has not joined; a trip shared by several people |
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

## Albums and prints: built, and what is next
Built: an album has a size (`trip.size`, by itself 8 photos a day and at most 100; 20 a day for a part); prints cover every big occasion, then what the
trip was about, then views; albums of a journey and its parts are made together; an album that was asked for or made can still be changed, and
the one in Immich follows on request, asked by anybody who was on the trip; whose a shared album is follows a rule on the Settings page
(`album_owner`: whoever has the most photos in it, or took the most on the trip, whoever asks, or one named person, with a rule for trips that person was not on); photos that turn up later wait beside a made album; Immich keys are kept encrypted in Almanac's own database (`almanac/vault.py`). Rules: `contracts/worth.toml`.
A print is in the album too. How many prints an occasion gets follows how much it matters; those that just missed it are listed as "Nearly a print" for a person
to decide. Each photo shows what spoke for it (`trip_asset.facts`), can be scored by hand, and every list can be sorted. Photos nobody wrote about take the
occasion of somebody else's of the same hour and place. With `write_back`, scores go into Immich as tags and stars (`publish/scores.py`), and with `write_words` captions; what people change in
Immich counts here (`almanac/heard.py`). Next: likes of several people together as a reason of their own, and learning a person's taste from what they take out. With
`send_shared`, photos others put into a shared album of a trip are scored, labelled and written about too. Photos of somebody who was there but shared none are offered on the trip's page, and with `admins_lend` an admin
can say yes for them (`almanac/lend.py`); guests' photos go into the album with the guest's own key. A run can be told to start later (`work.starts_at`).
Photos of people in `auto_add`, or who said yes themselves, count on the trips of the others who were there (`lent.state='here'`, sorted in at the end of a run's sorting). Albums people
made are linked to a trip instead of naming it (`almanac/linked.py`), what a day was can be said (`day_name`), a festival kept a day or two off is known by its signs (`days.toml`), and earlier words can be put back (`trip_words`). With `same_people`, one person in
several libraries is one person (`almanac/people.py`); people are named on the Library check page with their pictures in view. Those closest to somebody count in the worth of a photo
also at home (`Profile.closeness`). Next:
- Very small trips (under 8 photos) into one album a year.
- Propose albums to people in their own Immich.
- Make the Immich key at sign-in, with the person's yes, instead of asking them to paste one.
- Learn from the prints and photos people take in and out.

## Later: credits
Built: credits, managers, requests and mails (see [the console](console.md#credits)). Still open:
- Ask first before the texts of a trip with several people are written again. So far the page only says that everybody on it sees the new ones.
- Settings that only a manager may change should be off for everybody else. So far the server refuses them after "Save".

## Later: photos of which Immich has lost the file
Built: photos without a readable small copy are left out of albums and sheets and come back by themselves; the price says how many; a trip that
cannot be prepared is passed over and named. Still open:
- A list of them for an admin, and how to have Immich make the small copies again.
- Say errors in plain words on the page, with what to do.
- Before a print: whether the original is there and whole.

## Later: check the models against a person
- The benchmark compares only sheets that a run and a person both labelled, which are few. Ask the models about everything a person has
  labelled or scored, as a step of a run with its own price, and keep these answers apart from those that albums are made of.

## Later: look into an earlier run
- A click on a row under "Earlier runs" opens that run with an address of its own (`/runs/<id>`): the card as it was while it ran, with
  every step, its numbers, cost against the estimate, time taken, the price that was agreed to, who was told what, and pauses with their reason.
- Each step links to its own results of that run: photos scored (with score and which model), contact sheets labelled (with the labels),
  texts written (with the prompt's facts and what the judge flagged). From each result a link to its trip.
- Failures and stand-ins by name: what failed and why, and which sheets one provider refused so that another model labelled them. The
  table says 0 failed although some were refused. The reason is in `model_call.problem` and the job in `model_call.job_id` since migration 0032.
- Jobs, calls, answers, scores and texts all have a `work_id`. A later run that writes a text anew takes it over, so an earlier run shows
  how many it made and which of them still stand.
- Times follow the browser's time zone (`web/lib/format.ts`), and some browsers always say UTC: name the zone, or make it a setting.

## Before Phase 2 publishes to a live server
- Check SQL-written stacks, albums, ratings and memories in the web and mobile apps.
- Test restore of a backup that contains the `almanac` schema.
- Check the Immich roadmap: automatic burst stacking and smart memories are listed there.
