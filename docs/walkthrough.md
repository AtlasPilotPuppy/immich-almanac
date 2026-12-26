# From a photo in Immich to a caption, step by step

What the code does today, in order. "Leaves" says what leaves the server. Rules behind it: [security](security-privacy.md).

| # | Step | From | Makes | Leaves |
|---|---|---|---|---|
| 1 | Read | Immich's database, read only: time, place, camera, file name, checksum, favourites, stacks, CLIP vectors, faces and names, birthdays, text read in photos, partners, albums | one table per person in memory | nothing |
| 2 | Check the source | camera, file name, dates, speed between places | received, scanned and wrongly dated photos are set aside | nothing |
| 3 | Hold back | CLIP vector against private, paper and screen descriptions; amount of text; a person's word | why each photo is left out; a RAW and its JPEG are decided together | nothing |
| 4 | Moments | pauses of 30 minutes, or 10 with a change of scene | `moment`, `moment_asset` | nothing |
| 5 | Trips | nights away from home, joined for people who were really together; chapters and big days | `trip`, `trip_asset` | nothing |
| 6 | Contact sheets | up to 12 tiles of 250 px for each moment of four photos or more | one JPEG and its hash | nothing |
| 7 | Quick look | a person allows exactly that sheet | go-ahead with the hash | nothing |
| 8 | Labels | the sheet, weekday, month, hour, town, places nearby, tag hints, option lists | three small models, two must agree; one sentence each, best tiles | the sheet and those lines |
| 9 | Facts | everything above, and the knowledge below | one card per occasion | nothing |
| 10 | Captions | card and sheet; for a key picture one photo of 512 px | a middle model for occasions, the top model for key pictures and albums | cards, sheets, key pictures, first names if approved |
| 11 | Check | rules here, then a decision model per sentence | asked for once more, or flagged; the weight of each occasion makes the big days | card, text, sheet |
| 12 | Album | a person's yes | an album through Immich's API with that person's key | nothing outside the server |

## The card

A writer gets facts in four grades. **Measured**: clock, sun, light from exposure, movement, height, who held the camera, place in the
story. **Confirmed**: what a person said. **Matched**: place, weather of the area, who was recognised and where they stand, labels two
models agreed on, what each model saw, harmless signs. **Hints**: labels of one model, nearby hamlets, the occasions before and after,
holidays, birthdays. Hints may never be repeated as facts.

## Knowledge added to it

| Source, kept as local files | Gives |
|---|---|
| GeoNames | villages, city quarters, waterfalls, beaches, springs |
| Natural Earth, OurAirports, park outlines | lakes, parks, airfields |
| ERA5 grid files | temperature, wind, snow and cloud of the wider area; hail reports in the US |
| Our own two layers of activities, with what each person adds | the options a model may answer with |
| Relationships and household dates | who lives together, so who counts as company; never sent |

This is a place index and a word list, not a graph that is walked. Coordinates are looked up locally; weather files are fetched for the
whole world, so nobody learns which place was asked about. Tested reasons: [knowledge graphs](research/knowledge-graphs.md).

## Weak spots

1. A contact sheet can show a RAW beside its JPEG and several tries at one picture, so models look at half as many different photos.
2. No photo is picked by quality yet: see [quality gate](pipeline/quality-gate.md).
3. Moments of fewer than four photos get no labels and no caption, though they are in the album.
4. The local tag hint can be wrong and is still shown to the models.
5. What one small model misread stands in the card as "matched", with the same grade as what two agreed on.
6. The place index is not a graph: it does not know that two places belong together, or what a festival or a rite is.
7. Words on signs hardly ever reach a card.
8. Life near home has moments but no result. Videos are ignored.
