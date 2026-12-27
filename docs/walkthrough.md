# From a photo in Immich to a caption, step by step

What the code does today, in order. "Leaves" says what leaves the server. Rules behind it: [security](security-privacy.md).

| # | Step | From | Makes | Leaves |
|---|---|---|---|---|
| 1 | Read | Immich's database, read only: time, place, camera, file name, checksum, favourites, stacks, CLIP vectors, faces and names, birthdays, text read in photos, partners, albums | one table per person in memory | nothing |
| 2 | Check the source | camera, file name, dates, speed between places | received, scanned and wrongly dated photos are set aside | nothing |
| 3 | Hold back | CLIP vector against private, paper and screen descriptions; amount of text; a person's word | why each photo is left out; a RAW and its JPEG are decided together | nothing |
| 4 | Stack | the same view from one camera within five minutes, at least 95% alike; RAW with its JPEG | one frame stands for each picture: the marked one, else the clearly sharper one where this kind of photo has to be sharp, else the first (`moment_asset.behind`) | nothing |
| 5 | Moments | pauses of 30 minutes, or 10 with a change of scene | `moment`, `moment_asset` | nothing |
| 6 | Regional knowledge | the country of a moment | the kept day it was, eves included, and whether the photos look like it; well-known dishes if something looks like a meal, customs | nothing |
| 7 | Trips | nights away from home, and days that led more than 50 km away, joined for people who were really together; chapters and big days | `trip`, `trip_asset` | nothing |
| 8 | Knowledge graph | for whoever ticked it on the setup page: towns, named people, festivals, agreed labels | `node`, `edge`; only new and changed occasions are written | nothing |
| 9 | Contact sheets | up to 12 tiles of 250 px, one frame of each picture, for each moment of four different pictures or more | one JPEG and its hash | nothing |
| 10 | Quick look | a person allows exactly that sheet | go-ahead with the hash | nothing |
| 11 | Labels | the sheet, weekday, month, hour, town, places nearby, tag hints, regional words, option lists | one larger model, and a small one where it was unsure (other routes can be chosen); one sentence, best tiles | the sheet and those lines |
| 12 | Facts | everything above, and the knowledge below | one card per occasion | nothing |
| 13 | Captions | card and sheet; for a key picture one photo of 512 px | a middle model for occasions, the top model for key pictures and albums | cards, sheets, key pictures, first names if approved |
| 14 | Check | rules here, then a decision model per sentence | asked for once more, or flagged; the weight of each occasion makes the big days | card, text, sheet |
| 14a | Score | each trip photo once, a small copy without anything the camera wrote | a score, what it expresses, the kind, from the critics; the copy is deleted | the copy, what was measured, date, place and occasion as far as allowed, first names if approved |
| 14b | Choose | quality (a person, a vision model's draft, or this server's guess), people, occasions, days, expression | what goes into the album, and what is worth a print, each with its reason; a person can change both | nothing |
| 15 | Album | a person's yes | an album through Immich's API with that person's key | nothing outside the server |

## The card

A writer gets facts in four grades. **Measured**: clock, sun, light from exposure, movement, height, who held the camera, place in the
story. **Confirmed**: what a person said. **Matched**: place, weather of the area, who was recognised and where they stand, labels two
models agreed on, things at least two of them named, what a dish or custom is, earlier visits to a town, harmless signs. **Hints**: labels and
sentences of one model, nearby hamlets, the occasions before and after,
holidays, birthdays. Hints may never be repeated as facts.

## Knowledge added to it

| Source, kept as local files | Gives |
|---|---|
| GeoNames | villages, city quarters, waterfalls, beaches, springs |
| Natural Earth, OurAirports, park outlines | lakes, parks, airfields |
| ERA5 grid files | temperature, wind, snow and cloud of the wider area; hail reports in the US |
| Our own two layers of activities, with what each person adds | the options a model may answer with |
| python-holidays | festivals by country, also those that move, up to two days before and after |
| `contracts/knowledge/days.toml` | days that are no public holiday (New Year's Eve, Halloween) and how a kept day looks |
| OpenSkiMap | open ski areas of the world |
| Wikidata | the best-known dishes of each country, with what they are |
| `contracts/knowledge/customs.toml` | customs a camera may see, with what they are |
| Relationships and household dates | who lives together, so who counts as company; never sent |

Coordinates are looked up locally. Weather files, dishes and festivals are kept for the whole world, so nobody learns which place was
asked about. Regional words are options, not findings: the model is told that most photos show none of them. On a sample of food and ceremony
sets they made vague words more exact, and no model named a dish that was not there. Tested reasons: [knowledge graphs](research/knowledge-graphs.md).

**Was it an event?** The date alone is no evidence: most people do nothing special on most holidays. The local tagger alone is a weak hint. Together they are a good one: a set is
"likely" New Year's Eve when it was taken on that day (or before four the next morning) and the tagger, which knows no dates, sees it too. Labellers, critics and caption cards are told,
and labellers are asked to choose a celebration only if the photos show it.

**A person's own graph** (`almanac/graph.py`) links each occasion to towns, people, dishes, customs, festivals and activities. It is built
only if they ask for it, kept, and brought up to date with every run by comparing a stamp of each occasion's facts. Homes, held-back photos and
people on old prints stay out. Switched off, it is kept but no longer updated, and can be deleted. Writers get one thing from it: earlier visits to
a town, counted only from allowed sets whose photos everybody on the trip may see; the text ends with their go-ahead.

## Looking through the tags

"Tags" on the page shows a trip occasion by occasion: every label with how many models saw it, each model's sentence, and each photo with its kind,
sharpness, light and the number of frames behind it (`almanac/tags.py`). Labels can be switched off, added or confirmed. For a photo one can set the
kind, sharpness, subject, light, "one of the best" or "leave out", and choose which frame stands for the picture. A person's word wins and stays through
every rebuild. Frames and album photos follow with the next build, captions when they are written again. Nothing leaves the server. Only people who share
one library correct tags; in an album of several people, and on a partner's own trip, one only looks and sees no added tags or sentences that only the
owner has. "Maybe soft" only
means among the softest eighth of its kind, not that the photo is bad.

## Weak spots

1. Sheets allowed before stacking came first can show a picture more than once. `Pipeline.redraw` draws new ones, but each needs a new look,
   and the models are asked again.
2. The choice of the sharper frame has not been compared with people's own choices yet: see [quality gate](pipeline/quality-gate.md).
3. Moments of fewer than four different pictures get no labels and no caption, though they are in the album.
4. The local tag hint can be wrong and is still shown to the models.
5. The graph is used for earlier visits only. It could answer who was where with whom, and what is new on a trip.
6. Words on signs hardly ever reach a card.
7. Videos are ignored.
