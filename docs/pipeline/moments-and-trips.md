# Moments, events and trips

**In:** assets (after stacking), location, faces. **Out:** `moment`, `event`, `trip`, albums.

## Levels of time

| Level | Spans | Built from | Example |
|---|---|---|---|
| Stack | seconds | near-identical shots | a burst |
| Moment | minutes to an hour or two | time, scene, place | launching the paraglider |
| Outing | part of a day, one area | moments, pauses <= 3 h, jumps <= 25 km, day ends at 04:00 | a flying day |
| Trip | nights away from every home | days whose photos are > 50 km from home | a week of bush flying |
| Day trip | one day without a night away | reached > 50 km from every home, with 10 good photos more than 5 km from it | a flight and back before noon |
| Near home | one day in no trip | two signs that something happened | a birthday, friends for dinner |
| Journey | several stays away | a trip with two or more chapters | a month abroad |
| Chapter | some days of a journey | nights around one base | three days at one strip |
| Big day | one day of a journey | far more photos than its usual day | a wedding, a first flight |
| Multi-day event | neighbouring days near home | outings that share an occasion or people | a wedding, a holiday, a visit |
| Series | months or years | outings or trips with the same activity | a ski season, a yearly reunion |

Each level only points to the one below, so a moment is judged once and its answers add up: a trip's
activities, scenes and people are those of its moments, weighted by how much each matters. No image is
sent again to describe a trip; the storyline model reads the moments' answers. A trip or a multi-day
event is optional, and most outings belong to neither. People can rename, split, merge or move any
level, and a later run never undoes that.

## Moments (per owner)

Walk assets by local time. Start a new moment when any holds:
- gap > 3 h;
- gap > 45 min and no shared recognised face;
- distance > 2 km and gap > 10 min;
- the local day changes and gap > 90 min;
- **the scene changes:** gap >= 10 min, at least two photos on each side, and the mean CLIP embeddings
  of the photos before and after (within the moment so far) have cosine similarity < 0.65. Apply again
  to each half. Time alone merges unrelated things done close together, such as photographing an
  object at home and then an outing.

The scene rule's numbers are starting values. They come from one merge a person confirmed (similarity
0.55, gap 13 min). Pairs with similarity 0.65-0.75 also
include real single occasions that move indoors or outdoors, so calibrate on moments people split or
left whole. When only the similarity or only the gap qualifies, keep the moment and offer the split in
the UI.

**Whose picture is it?** (`moments/origin.py`) A picture somebody sent often keeps its location, and would move its receiver there.
Each picture is one of three kinds, and only the first always has a say in where the person was:

| Kind | Known by | Says where the person was |
|---|---|---|
| own | a camera behind at least 10% of the photos within a month | yes |
| other | an original from a rarer camera, such as a friend's shared album | only on days when own photos have no place, and if it could be reached at 900 km/h from the own photos before and after |
| sent | no camera details, `-WA1234`, or an iPhone file named `.jpeg` | no |

On a day with own places, a received picture belongs only within 50 km of one. On a day without, it is also believed when it agrees with
a place settled within two days. All others lose their place, and are in no trip, title, contact sheet or list of companions.
Ignoring every received picture would be wrong: phones with location switched off are placed only by friends' originals.

Three kinds of picture say nothing about the day they are filed under. They are in no trip, on any day:

| Kind | Known by |
|---|---|
| Scan of an old photo | a file named `scan...`, or a scanning app or scanner as the camera |
| Dated when it was copied | the date in the file name is over 3 days earlier, or an export folder ("Photos from 2018") names an earlier year |
| Came with those | at least 50 files of one day are stamped with their file's time, and most of those that can be checked are wrong, or nearly all have no camera and came 15 or more a minute |

The date in the name or folder is the starting point for the later history correction; nothing in Immich is changed now.

**The same camera model** in somebody else's hand looks like an own camera. A short stretch of places that nobody could have reached
and left in the time between the longer stretches around it is taken as received.

**A photo of a screen, a monitor or a strip of film** keeps a picture of something else, taken to pass it on or to copy it. Such photos count as documents:
they are on no contact sheet and in no trip, wherever they were taken. The local model compares each photo with sentences for these and for what is
easily taken for them (somebody looking at a phone, a television, a drone controller). They are listed under Held back with this reason, and a person can put one back.

Exclude from moments: screenshots and documents, always; forwarded media and suspected scans of old photos.
Received or saved pictures are found by file name (`-WA1234`, `Screenshot...`) or by having no camera
make in a moment where most photos have one. Say why a photo was left out and let the user put it
back. Never apply the no-camera rule to a moment whose photos mostly lack camera details.

Family events merge several owners, so keep more than one moment open: an asset joins the most
recent open moment it fits, else starts a new one. Missing location never splits on its own. These
rules start stricter in time than immich-memories (10 min and 2 km, see research/prior-art.md);
calibrate both sets on the gold set.

## Missing location

Only part of a library carries GPS. For an asset without it, borrow from, in order: the same
owner's nearest shot within 30 min; another family member's shot within 30 min whose faces overlap.
Store in `inferred_location` with the source; never write it into EXIF.

## Home

Per owner and per calendar year: the ~5 km cell seen on the most distinct days. A change of cell
lasting more than 60 days is a move, not a trip. Allow the user to correct it.

A place lived in for 21 or more days within a year is a home as well (second home, family home, long
stay). Trips made from there count as trips; the stay itself does not.

## Trips

Consecutive moments more than 50 km from home, spanning at least one night. Bridge gaps without
location if the days on both sides are away; split when more than 2 calendar days are missing.
Start from `trip_detection.py` in immich-memories (MIT, research/prior-art.md).

Code: `prototype/almanac/moments/timeline.py` (one person), `trips.py` (a group). It is checked by people accepting or correcting trips, never
against albums they made earlier: hand-made names and groupings are inconsistent.

### Trips of a group
Each person's trips are found first, then joined when they overlap and the people were together: the middles of
a shared day lie within 50 km, or their closest photos do on at least half of the shorter trip's days. Meeting
on one day of two long journeys does not join them. Photos others took beside the travellers count too.

**Who was really there** (`trips.there`). Sharing a library does not put two people on one trip, so every joint trip is checked day
by day, using each person's own camera only:

| That day | Counts as |
|---|---|
| photos within 50 km of each other, away from a home of both | together |
| one took a photo of the other, and they were less than 200 km apart or one has no place | together |
| photos further apart | apart |
| no photo, but the same place the day before and after | there on that day too |
| no evidence | like the nearest day that has some; one day apart does not end a trip |

Days apart become a trip of each person alone, listed and offered only to them. One meeting does not make a longer stretch joint.
So partners need no start date for trips: before they knew each other there is nothing that shows them together.

### A trip that is not over
A trip counts as under way until everybody on it has taken a photo at home again, or until there was nothing new from it for 3 days (`trips.away_until`, `trip.open_until`).
Somebody without a photo since may still be on the way, so they do not end it. Moments near home are never under way.
As it grows it stays the same trip: one that was under way at the last look is found again when nearly all of its photos are in the new one, even if that is ten times as
long (`trips.same`). Its days and places follow also after its album was made; its words are left alone.

### Journeys and chapters

Code: `moments/chapters.py`. A **stay** is consecutive nights within 50 km of each other, by the last photo of each day. Two or more
stays of two nights make a trip a journey, and each stay a chapter. Three or more single nights in a row are a chapter on the road.
The way to a new place belongs to that place. The way back to somewhere they stayed before belongs to the outing, so two trips to the
hills from one city are: city, hills, city, hills, city.

- **Who was there**, per chapter: seen on two days or in five photos, or gave two photos to a shared album. People in only a photo or
  two are offered as a question, never assumed.
- **Big days**: at least 40 photos and 2.5 times the journey's usual day, five at most.
- **Names**: albums the group already has that lie mostly inside a part are offered as a name to tap. They are never used by themselves.
- A journey abroad is called after its country, since its chapters say where in it.
- Journey, chapters and big days are proposals of their own: one album for all, one for each part, or both.

Left out of the album: near-identical shots within ten seconds, hidden stack members, a second copy of the same
file, received pictures, screenshots and photos that look private. A trip needs 10 photos, or 20 inside a shared
album. If one album already holds most of a trip, the page says so and lists it apart.

### Titles and descriptions

Code: `prototype/almanac/moments/describe.py`, from the place layer (research/knowledge-graphs.md) and the
moments' answers, with no image sent.
- **Title:** the smallest area that covers the trip: a park, desert or island on at least 30% of its days,
  else a town on at least 60%, else regions, else countries. Home regions are skipped if the trip went beyond them.
- **Route** ("X to Y") when it ended far from where it began, with no stay of three days or more in one region.
- **With whom** ("With A and B in Place") when at least half of the moments looked at are home, meals, holidays or
  celebrations, and named people are there who are not seen all the time. A person can change any title.
- **Activity in the title** ("Flying in ...") only when at least half of the moments looked at show it.
  A nearby airfield is not evidence of flying.
- **Visited** means photos were taken there. Anything else is "near, to confirm".
- **Never offered:** accident, crime and burial sites. Open data lists many of them as ruins or monuments.
- A writing model gets these facts and may not add places, people or events that are not in them.

## Multi-day events near home

Dates and photo counts alone only show busy days, not why they belong together. Join neighbouring outings (at most 2 days apart) when they share an
occasion label (wedding, festival, visit) or mostly the same recognised people beyond the household.
Needs activity labels and faces, so it runs after detection. Use busy days only to rank what to offer.

## Photos without a place

Code: `gathered` in `moments/nearby.py`. Older cameras and scanners note no place, so no trip can be found from them. Two things tell what belongs together instead:

- **An album somebody made.** At least 60% of its photos that may be shown are scans or have no place, within 45 days: at least 5 scans, or 10 other photos.
  Scans come first, since many share one date that somebody guessed: the album is what they have, and what is left of that date is judged by itself.
- **Days in a row that look alike.** At least 10 good photos on each, no place on any, and a likeness of 0.85 or more between the average pictures of one day and the next.

Checked on photos with a place, with the place hidden (two libraries, 276 pairs of neighbouring busy days): 200 were of one trip, 61 both at home, 15 one of each. So such days
belong together, but it is not known whether they were a trip, and neither the page nor the writer says so. Of scans the writer is told only the year:
no hour, daylight, weather, festival or birthday that would follow from a guessed date.

## Big moments at home or near it
`moments/nearby.py`. Days that belong to no trip and no day trip, with at least 10 good photos. One sign is not enough, because a busy day can be
an ordinary one and the local tagger sees festivals where there are none. Signs are counted, all on the server:

| Sign | When |
|---|---|
| Far more than usual | 20 good photos or more, and three times what this person takes on a usual day at home |
| Celebration or show | the first guess of the tagger, for 30% of the photos |
| Festival | kept that day in that country, and the photos look like it, for 30% of them |
| Birthday | of somebody named in Immich with a date, who is in at least two of the photos. Counts double |
| Company | 4 people recognised or more |
| Rare visitors | 2 people or more who are seen on 3% of the days at home or fewer |
| Several took photos | two people who were together, 5 good photos each |
| An album | somebody put half of it, and at least 5 photos, into an album of their own |

Photos whose first guess is house work, gardening, papers or shopping do not count. How many signs are needed is a setting: 3 (only the clearest),
2 (the usual ones, default), 1 (many, also doubtful ones), or off. People share a moment only if they took photos close to each other within the hour.
It is a proposal like a trip, of one day. Its name says only what is certain (a birthday, a festival, who was there), never what it merely looks like; the page
lists the signs. Whoever was not part of it is not told whose birthday it was.

## Family events

Moments from different owners merge into an `event` when their times overlap or are within 30 min
and they share a place (< 1 km) or recognised people. Only inside a group, by the rule in
[decision 0005](../decisions/0005-shared-pools.md). Not built yet.

## Publishing

An album per trip once a person approves it, and later per moment rated significant. Not one album per moment: that would bury the
user's own albums. Album titles come from place and date until a model supplies a better one.

**Accept:** moment boundaries agree with the gold set (boundary F1 >= 0.8); every trip on a
hand-written list for one user is found; no trip inside the home cell.
