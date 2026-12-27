# Captions

**Status:** built (`context.py`, `weather.py`, `compose.py`, `captions.py`, `worker.do_caption`); first journey written, waiting for a person's verdict. **In:** moments, labels, trips and chapters, faces, places. **Out:** a caption per occasion and
key image, a title and text per album.

A caption is only as good as what its writer knows. So facts are collected first, free and on the server. Small models then say
what is visible. Only after that do larger models write, from facts and labels together.

## Layers

| Layer | Makes | By | Sends |
|---|---|---|---|
| 0 Facts | a context card per occasion | this server | nothing |
| 1 Labels | activity, scene, subject, light; `seen`: one literal sentence; `best`: up to three tiles | mid model (GPT-6.1 Terra), and a small one where it was unsure | contact sheet |
| 2 Occasion | one or two sentences on what was going on | mid model (GPT-6.1 Terra) | contact sheet, card, labels |
| 3 Key image | a caption for a picture worth showing alone | top model (GPT-6.2 Sol) | that picture at 512 px, card, occasion caption |
| 4 Album | title, text, one line per chapter | top model (GPT-6.2 Sol) | text only: outline, occasion captions, label counts |
| 5 Check | accepted, or written once more, or the plain facts instead | this server | nothing |

- Small models never write captions. They say what is visible, which stays true when the context changes.
- Context runs **down** before anything is written (journey, chapter, day, occasion), and captions run **up** afterwards.
- Photos are sent for layers 1 to 3 only. Better names, places or events later mean new text, not new labels.

## Occasions

Partners at the same event make two moments of it. Moments of one trip that overlap, or lie within 20 minutes and 1 km, are one
occasion with one caption. Its sheet takes the best tiles of both. Only for people of one pool (decision 0005).

## The context card

Every line has a source and one of three grades. The writer may **state** what was measured or confirmed, may use what was
matched only where the picture agrees, and may not state what was guessed.

| Part | Source | Grade | Sent today |
|---|---|---|---|
| Date and local time | camera | measured | weekday, month, hour |
| Sun: height, rising or setting, golden hour | computed from time and place | measured | no |
| Light: exposure of each picture, change over the occasion | ISO, aperture, shutter | measured | no |
| Place: town, region, inside a park or range | reverse geocoding, place layer | matched | yes |
| The area: height, water, summits, airfields, what it is known for | place layer | matched | names only |
| Movement: speed, straight line between airfields, climb | places and times of the photos | measured | no |
| Weather: temperature, wind, rain, snow, cloud; hail in the US | hourly weather of the area, see below | matched | no |
| Who: named faces, how many people, where in which tile | face boxes | matched; confirmed if a person said so | no |
| Event | a name a person tapped or typed | confirmed | no |
| Holiday or birthday that day | calendars, Immich birthdays | matched; only a hint | no |
| Text in the picture: signs, summit boards | Immich's text recognition, private text removed | matched | no |
| Where in the journey: chapter, day 4 of 9, before and after | chapters | measured | no |
| Labels and `seen` | layer 1 | matched when two agree | - |

**When facts disagree:** a person wins, then measurements, then what two models saw, then matches, then guesses. Low sun in the
morning is a sunrise, whatever a label says. A nearby attraction that is not in the picture is not mentioned.

**Weather** is that of the area, about 25 km wide, so it is a hint: "a windy hike" only when the picture agrees. It comes from ERA5, read as
one file for each hour of the whole world (Google's public copy, to about a week ago), and from NOAA's national list of hail reports.
Whoever serves these files learns which hours were of interest, never where. A valley is corrected for its height; in mountains the
temperature is given in words only. Station records were tried first and had nothing for many countries.

**Airports.** When a model saw a terminal, the place is the airport, not the village beside it.

**Place names.** Immich names the nearest larger town, which can be 10 km off. Three corrections, in this order: a quarter of a large city goes
by the city; a word from the family's own album names that is also a village on the map right there is what they call the place; else it is
"countryside about 9 km from" the town. Every village of the world is in the local index (GeoNames, 5.2 million).

**What the family calls it.** An album somebody made themselves is the best source for what an occasion was. It counts when everybody on the trip can see it, its maker
allows the cloud, at least 5 photos and 60% of it are from this trip, and 90% of those from within three days. Its name is a confirmed fact for every occasion with a photo in it, and for
what went on at the same time and place, also when no model has looked at those photos. It outranks what a small model read. Albums Almanac made never count.
Celebrations of one day that are within three hours and a kilometre, or in the same such album, are told as one (`compose.events`), and the text of a big day begins with
them. Changing the rules in `captions.toml` makes every text stale; a new fact on a card only the texts it is about.

**People** are P1, P2 on the card, with their place in the tile. Two settings decide what a writer gets, for the instance and for each person;
in a trip of several people the most careful choice counts:

| Setting | Careful (default) | Approved |
|---|---|---|
| `names_level` | P1, P2; names are put in on this server afterwards | first names |
| `signs_level` | harmless words only | also names, numbers and addresses; never passwords or papers |

Relationships stay with the person who set them and are never sent.

## Voices

Small models label, and are plain on purpose. The writers above them describe the moment, in a voice a person chooses: travel writer (default),
photographer, family storyteller, plain, or one they write themselves. What is true, how to find the moment and what the task is stay the same
for every voice and come first (`contracts/prompts/captions.toml`). An own voice is about style only, and is sent as typed.
Each text keeps its voice and a hash of the wording it was asked with, so voices can be compared side by side and only what changed is written again.

## Rules for the writer

- Say what makes this occasion different from the others, not what every photo shows.
- One idea, plain words, under 25 words for a key image. No praise, no mood nobody showed, no "captured", "memories", "adventure".
- No guesses about health, faith, pregnancy, how people are related or what they feel.
- Album text tells the journey in order: where, with whom, what stood out. It uses occasion captions, never labels alone.
- Leave a part out when the card does not have it. A short true caption is better than a full one.

- Look for one odd, specific detail somebody will smile at years later. Album texts put milestones first, such as a proposal or a puja.
- No he or she: the writer is not told, and would guess.

## Check

The server compares every name, person and number with the card, and looks for worn words and guessed pronouns. What is surely wrong is asked
for once more, with the fault named. What remains is a **flag**, shown as "please check" beside the text, and never hides it: a writer may well
know a mountain range that is not on the card. A flagged name stays flagged in every text that builds on it. A wrong activity is not found this
way, only by a person.

Two more checks send a text back: stock jokes, because texts are written apart but read together, and an album that leaves out a milestone its
occasions tell of, such as a havan or a proposal.

## The judge

A decision model (`judge` in the settings, here GPT-6 Luna Decisions) looks at every finished text with the same facts and picture the writer had.
It answers with probabilities (`contracts/prompts/judge.toml`): is this sentence supported, is something given to the wrong person, is the event that
mattered named, and how good is it (0 to 3). From 0.6 on a sentence counts as unsupported, and a quality under 1 as dull. The writer is then asked
once more, the better of the two texts stays, and what is still doubtful is a flag. A text a person picked is only flagged.

Tried on errors planted in true captions, at 0.6: 16 of 20 invented events, 17 of 20 captions of another day, 14 of 23 wrong people, 10 of 20 wrong
places (the server's own name check finds those). Of 108 real texts it doubted 8, nearly all with reason: who wrote on a whiteboard, who flew. So it
is a second pair of eyes, not proof. About $0.0003 a text.

**What mattered.** The same model weighs all occasions of a trip against each other, from facts and captions, without pictures: routine, pleasant, a
highlight, a milestone. The days with an occasion of 1.8 or more are the big days, at most one in three on a long journey, five otherwise. Before that,
big days are those with the most photos, which misses short ceremonies. The weight is also meant for highlights, recaps and print picks.

What stops a caption before it is written is noted too, and the page says why and where to change it: a go-ahead taken back, a picture held
back, a stricter setting, a provider the page had not named, a sheet drawn again.

Medical care is never described: one model that sees it is enough. Its photos are then held back, unless a person said they are fine.

Captions are stored with their card and the prompt version. When a person corrects a name or event, only captions whose card
changed are written again. Words a person typed are never replaced, and serve as examples of their style.

Captions stay in Almanac and in album descriptions a person approved. Writing them into Immich photo descriptions is a separate choice.

## Which pictures get one

Key images only: the `best` votes, then variety over the chapter's occasions and days. Three to six per chapter,
one to three per big day, and in all as many as the trip is special; a person can change the number on the Trips page. The others keep the caption of their occasion, for search.

## Cost

Prices, what is sent and how it is kept low: [costs](../costs.md). Sol writes only for special trips, and the more special, the more key pictures.
Terra writes everything else, and gives the labels.

## Pilot before the whole library

The first round compared a short and a full card in a factual tone. The person found it clinical, so the second round writes one long journey in
the travel voice, and some moments in the others, side by side. **Go on** when a person has picked a voice and at most 1 in 20 states something false.
