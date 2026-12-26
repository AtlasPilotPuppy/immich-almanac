# Requirements added after the first plan

Agreed scope. R5 is built and R1, R3 and R4 in part; R2 needs a full spec before its phase starts.

## R1. Dimensions
A moment is described along separate dimensions. Mixing them in one list made people file "lake" and
"children" as activities.

| Dimension | Kind | Source |
|---|---|---|
| Activity | two layers, up to three | image model |
| Scene (mountains, desert, snow, lake, city) | all that apply | image model |
| Who and what (children, group, dog, food, scenery) | all that apply | image model; counts from faces |
| Light and weather | all that apply, may be empty | image model |
| Who with (family, friends, partner) | all that apply | local only: named faces and the user; never sent |
| How much it matters | everyday, nice, special | image model as a hint, the user decides |
| Place and time | from GPS, neighbours and dates | local, no model |

All image dimensions are asked in one request, so the photos are paid for once. Each can filter
search, albums and books ("desert trips with the dog"). Users can add options to every list except
how much it matters. Defaults: `contracts/taxonomy/facets.toml`.

### Two-layer activities
1. Every moment gets a **group** (snow sports, air sports, celebrations) and, when clear enough, a
   **specific activity** (backcountry skiing, resort skiing, snowboarding, snow kiting).
2. Two steps: find the group, then choose only among that group's activities. "Cannot tell which"
   is a valid answer and keeps the group alone. A moment may have up to three activities.
3. **Users can add to both layers** in the web UI, and rename or hide defaults for themselves. An
   admin can promote a user's addition to the whole server.
4. Ids never change, in any dimension; names can. Merging two activities keeps the old id as an alias.
5. Adding an activity rechecks only moments already in that group, newest first, within the budget
   and only for that user. The UI shows the estimated cost first. A new group rechecks moments marked
   "none of these" first.
6. A person's correction always wins and is never overwritten by a later run.
7. **Setting up a personal hierarchy.** Defaults cannot cover everyone's hobbies (bush flying, paragliding).
   Users can add entries by hand, or describe what they do in a sentence or two and let a language
   model draft groups, activities and matching scenes and subjects:
   - the draft reuses existing entries, and names what tells close neighbours apart (paragliding or
     hang gliding, a paved airfield or a bush strip);
   - nothing is added until the user accepts, edits or removes each line;
   - only the text they typed and the current list of names are sent, no photos and no other user's
     entries, and only if the user's consent setting allows cloud use;
   - accepted entries follow rule 5, so moments already in the group are checked again.
8. An entry may carry a Wikidata id, for synonyms and translations. It is suggested by name search on the
   word only and accepted by a person. The hierarchy stays ours (research/knowledge-graphs.md).
9. Every dimension has its own search-or-add box. Nothing is mandatory except one activity, and a
   blocked button always says why. The picker is search-first, shows groups before activities, offers recently used ones, and works
   by keyboard and on a phone.

Defaults: `contracts/taxonomy/activities.toml`.

## R4. Longer spans of time
1. Moments build outings, and outings build trips or multi-day events, with series above them
   (docs/pipeline/moments-and-trips.md, "Levels of time").
2. A person can browse, rename, split, merge and correct every level, and make an album, book or recap
   from any of them.
3. A trip may include several family members' moments, following the sharing rules in R2.

## R3. Detect, then accept or correct
1. Models fill in every dimension; a person accepts with one action or corrects. Agreement between
   small models is shown as filled in, a single model's guess as "maybe".
2. A photo can be taken out of a moment, or put back, by tapping it. Automatic removals show why.
3. A person can split a moment between two photos, or merge neighbours. A split or merge is never
   undone by a later run, and both are used to calibrate the splitting rules.
4. Corrections are kept as the truth, and used to measure and tune detection for that library.
5. Nothing is sent for detection until consent covers it (here: a quick screen of the sets).

## R5. Before the first paid run
1. **Library check**, free and local: photos with a place by year, before and after borrowing from neighbours;
   cameras that save no place; people worth naming first; received pictures and photos without camera details.
   Each finding says what to do in Immich and roughly how many photos it helps.
2. **Setup:** hobbies, own activities and tags, who lives in the household, which models, what they may know
   about places, and consent. The page warns about what is missing. Only consent blocks.
3. The estimated cost and the hard limit are shown beside the button that releases photos.
4. Providers and models are the admin's list; users pick a route from it. A router can be one of them.
5. One approval per trip, then an ordinary Immich album that everyone in the group sees.

## R7. Who lives together
Almanac guesses who lives with a person and asks: "Do you live with X?". The guess uses libraries shared both ways, and faces
that person has named which appear at home in at least 15% of the weeks with photos there, over the last year. Nothing counts
until it is confirmed, and a "no" is remembered. Two people's photos coming from one house is **not** used, because the question
would tell where somebody lives. Confirmed people are never named in trip titles. Built.

**Since when.** People move in and partners change, so each may have a first and last month. Outside it they count as a companion. For
partners who share both ways the page suggests the first month from which they are regularly in the same place or photo, beside
the month sharing began, which is usually later. Both already see each other's photos, so this tells neither anything new. Built.

**Relationships** (partner, mother, uncle, or any own word) are set beside it. They are separate from living together, belong to
the person who set them, and are shown to nobody else nor sent to a model. Later uses: people albums ("with my parents"), whom to
suggest for [shared trips](pipeline/shared-trips.md), and photo books. Storing and editing is built, the uses are not.

## R6. Trips with people who do not share their libraries
Almanac notices on the server that several people were on a trip together and asks each for the specific photos an album
needs. Opt-in on both sides, each person picks from their own photos, and nobody sees anything before its owner releases it.
Design: [shared trips](pipeline/shared-trips.md).

## R2. Things people can make
| Item | Built from |
|---|---|
| Trip album | a trip and its moments |
| Trip photo book | a trip, with places, dates and a storyline |
| People album | one or more named people, over a period |
| People photo book | the same, laid out by year or theme |
| Yearbook | a year of moments, balanced across months and people |
| Calendar | 12 months plus cover, one or more picks each, optional birthdays |
| More later | cards, posters, wall prints; new types should not need a new pipeline |

1. **Who:** admins, and the Immich users an admin allows, per item type. Off for others by default.
2. **Whose photos:** the creator's own and those already shared with them in Immich. Being an admin
   does not give access to other people's photos. Adding someone else's private photo needs their yes.
3. **Flow:** choose type and source, get a draft, edit (swap, reorder, crop, captions, cover),
   approve, export. Nothing is shared or exported without approval.
4. Albums are ordinary Immich albums. Books and calendars are Almanac documents that point to Immich
   photos, exported as print-ready PDF and as page images.
5. **Print quality:** originals are read only at export, locally. Warn below 250 dpi at the printed
   size. Bleed, safe margins and page size come from a chosen preset.
6. Never cut a face when cropping. Do not repeat near-identical photos. Leave out sensitive photos and
   events unless the owner adds them.
7. A draft keeps its content when moments are recomputed; the UI offers the changes instead.
8. Undo and an audit record apply, as for every other write.

**Open:** which print sizes and services to support first; whether several people can edit one book;
whether captions are written by a model, by people, or drafted and then edited; languages.
