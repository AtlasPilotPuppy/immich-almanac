# Plan: queue, sharing with guests, map and timeline

Planned and decided 2026-12-27, and built the same day, except what "Not built" at the end names. The order is that of the steps. What is measured or read in Immich's code (v4.0.0) says so.

## 1. A lasting home for the queue
**Now.** The queue is a table in Postgres (`almanac.job`, `almanac/jobs`). A worker takes a job with a lease (`FOR UPDATE SKIP LOCKED`); if it dies, the lease ends and
another takes the job. Failed jobs are tried 5 times, then kept as `dead` with the reason. A job is written in the same transaction as what it belongs to, which a queue in Redis cannot do.
**Keep it.** Thousands of jobs a day are far below what this can do, and a Rust worker can use the same table.
**Missing.** The prototype's database is the test container, which does not start again after a reboot, and neither do the page and the runner.
- A Postgres of its own for Almanac, with a restart policy and a nightly dump of which a restore is tested. Page, runner and worker become services of one stack.
- Immich's own database is read directly, so new photos are seen within one look. Its login may also write a few named columns, if an admin switches that on; whatever Immich's API can do goes through the API, because then its apps hear of it.
- A Queue page: waiting, running, failed with the reason, "Try again", and what waits for a person, a key or money. Jobs set aside on purpose are not shown as failed.
- Finished jobs stay: earlier runs are counted from them, and a row is tiny.
**Done when** the machine can be restarted in the middle of a run and the run goes on without a photo paid for twice.

## 2. Who gets an album
**Now.** The album goes to those whose libraries the trip was built from. Others with an account who were there are only asked in as guests when their photos are added.
- Everybody with an account who was there gets it, also in albums made before. Setting "Who gets an album": everybody with an account who was there (seen on the photos, or took photos there), only those whose trip it is, or ask each time. Changeable for each trip.
- Immich has no place for the address of somebody without an account: a person there has a name, a birthday, a picture and a colour, and the only addresses are those of accounts. So Almanac keeps them, tied to the person in Immich, whose name stays the one given there.
- Contacts (`contact`: name, addresses, the person in Immich, who added them, no longer wanted). An address is typed once; afterwards the trip page proposes those seen on its photos, and any field completes names. "Seen here, no address yet" asks for one.
  Contacts can be read by those who may use the page, are never sent to a model, and can be deleted.
- Each guest gets a link of their own to the album (`POST /shared-links`), so that one can be ended without the others. Settings: guests may add photos, may download, password, ends after.
- The mail is sent by the worker through the server's own mail relay: title, one picture (optional, off), the link. One press sends it, with the names and addresses shown first; sent, failed and ended are shown. By itself only if switched on.
**From Immich's code.** What is uploaded through a link belongs to whoever made the link, and once an upload is finished Immich no longer knows which link it was (`asset_upload` is emptied). So:
- The album's owner makes the links, and guests' photos land in the owner's library. No account of its own for guests.
- Whose photo it is: the only guest with a link, or the same camera as before; otherwise "a guest", and a person can say who.
- A link works for whoever has it. The page says so before it is sent.

## 3. Photos that others add later
- Each look compares the albums Almanac made with what is in them. A photo that is not ours is new, whoever added it.
- Then, on the server: copies, documents, private ones, stacks, time and place. Only the best frame of a stack is scored, on contact sheets as in every run. It takes the occasion of the photos of the same hour and place.
- It can become a print, a favourite or a cover. It stays in the album in any case: a person put it there. It never changes a title, text or caption; "Write anew" is a button.
- A photo with no occasion near it is listed for a person and not sent to a model that writes.
- They count as photos of the album's owner: the same rules, the same budget. Private ones are never sent.

## 4. Overview by person
- Images by year, stacked by person. A row of people switches them on and off; each keeps their colour. More than 8 at once: the rest is "Others".
- Count by: images, kept, scored, on trips, with a place, left out and why, camera. By year, month or weekday. A table of the same numbers.
- A click on a column opens the trips and photos behind it, only those the viewer can open in Immich.

## 5. Places
**Now.** Town, region and country come from Immich, and named places nearby from the local index; both reach labels, titles and captions.
- Fill the gaps: photos that have a position but no town, from the local index; photos on trips without a position, from the neighbours in time, marked as inferred.
- Keep the stops of a trip with their positions, times and photos (`trip_stop`). Today only their names are kept.
- Map page (MapLibre): groups of photos that open as one zooms in, trips as lines, filters for people, years and activities. Private places: a home is shown as an area.
- The map comes from a free OpenStreetMap service. This server fetches the pieces and keeps them, so the service sees the server and never who looks at what. Which service is a setting; a file of one's own works too (the whole world is about 110 GB).

## 6. Who, when, where
- One page with the map above and the timeline below, a lane for each person, trips as bars, joined where people were together.
- Choose people: "all of them together" or "any of them". Drag over the timeline and the map follows; move the map and the timeline shows what was there.
- A trip opens in a side panel: cover, people, days, album, prints. Play goes through the stops in order.
- Works by keyboard, and as a list on a phone.

## Order
1, then 2 and 3 together, then 5 and 6 on the same data, then 4. Only step 3 costs money for models.

## Not built
- For a guest's link: a password, an end date, whether photos may be downloaded, a picture in the mail, and mails by themselves.
- Which guest took a photo. The page says "guests"; the album's owner can say it was no guest.
- Overview by month and weekday. Trips as lines on the map of all photos, and filters by activity there.
- Dragging over the timeline. Replay goes from trip to trip, not from stop to stop.
- `trip_stop` turned out not to be needed: the stops are worked out when somebody looks, in a third of a second for 84 trips.
- A home as an area on the map: everybody sees there only photos they can open in Immich, whose own map shows the same points.
- The nearest town is told to caption writers only for occasions without a text. A new fact would have had hundreds of texts written again.
