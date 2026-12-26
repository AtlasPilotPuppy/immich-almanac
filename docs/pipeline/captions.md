# Captions

**Status:** built (`context.py`, `weather.py`, `compose.py`, `captions.py`, `worker.do_caption`); first journey written, waiting for a person's verdict. **In:** moments, labels, trips and chapters, faces, places. **Out:** a caption per occasion and
key image, a title and text per album.

A caption is only as good as what its writer knows. So facts are collected first, free and on the server. Small models then say
what is visible. Only after that do larger models write, from facts and labels together.

## Layers

| Layer | Makes | By | Sends |
|---|---|---|---|
| 0 Facts | a context card per occasion | this server | nothing |
| 1 Labels | activity, scene, subject, light; `seen`: one literal sentence; `best`: up to three tiles | three small models, two must agree | contact sheet |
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

**Place names.** Immich names the nearest larger town, which can be 10 km off. Three corrections, in this order: a quarter of a large city goes
by the city; a word from the family's own album names that is also a village on the map right there is what they call the place; else it is
"countryside about 9 km from" the town. Every village of the world is in the local index (GeoNames, 5.2 million).

**People** are sent as P1, P2, with their place in the tile. Names are put in afterwards on this server, so none is sent. Relationships
stay with the person who set them and are not used in text that others see.

## Rules for the writer

- Say what makes this occasion different from the others, not what every photo shows.
- One idea, plain words, under 25 words for a key image. No praise, no mood nobody showed, no "captured", "memories", "adventure".
- No guesses about health, faith, pregnancy, how people are related or what they feel.
- Album text tells the journey in order: where, with whom, what stood out. It uses occasion captions, never labels alone.
- Leave a part out when the card does not have it. A short true caption is better than a full one.

- Look for one odd, specific detail somebody will smile at years later. Album texts put milestones first, such as a proposal or a puja.
- No he or she: the writer is not told, and would guess.

## Check

The server compares: every name, place, person and number must be on the card, and some words are never allowed. A wrong activity is not found
this way, only by a person. One failure: asked once more with the fault named. A second
failure: the plain fact caption ("Town, 18 November, afternoon").

Medical care is never described: one model that sees it is enough. Its photos are then held back, unless a person said they are fine.

Captions are stored with their card and the prompt version. When a person corrects a name or event, only captions whose card
changed are written again. Words a person typed are never replaced, and serve as examples of their style.

Captions stay in Almanac and in album descriptions a person approved. Writing them into Immich photo descriptions is a separate choice.

## Which pictures get one

Key images only: the `best` votes, then variety over the chapter's occasions and days. Three to six per chapter,
one to three per big day. The others keep the caption of their occasion, for search.

## Cost

List prices of 2026-12-25 per million tokens in / out: Terra $1 / $5, Sol $2 / $10. A contact sheet measured 860 tokens on both.
Terra costs half with Flex. Sol's half price needs the Batch API, which stores files for a while, so it is not used.

| Unit | Tokens in / out (assumed) | USD each |
|---|---|---|
| Labels, three models, one sheet | measured | 0.002 |
| Occasion, Terra | 2,400 / 300 | 0.004, Flex 0.002 |
| Key image, Sol | 2,000 / 250 | 0.0065 |
| Album, Sol | 4,000 / 600 | 0.014 |

Measured on the first journey (74 sets, 68 occasions, 30 key images, 10 albums): labels 0.0021 a set, occasion 0.0018, key image 0.0023, album 0.0036.
One clean pass costs about $0.40; the pilot cost $0.85 with 30 texts written twice for comparison and several rounds of corrections.

## Pilot before the whole library

One long journey, end to end, about $0.80. A person sees the captions side by side without being told which is which:

1. Terra with today's context against Terra with the full card: does context pay?
2. Terra against Sol on the same key images: does the larger model pay?
3. Every caption is marked right, wrong or dull. **Go on** when at most 1 in 20 states something false and the full card wins at
   least 2 of 3 comparisons. Otherwise fix the card first, not the prompt.
