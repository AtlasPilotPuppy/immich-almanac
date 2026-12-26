# Can an open knowledge graph help?

Checked 2026-12-25. **Yes, as a place index and a naming aid. No, as a way to recognise what is in a photo.**
A knowledge graph holds facts about things, not pictures. It can say "this spot is a small airfield" or
"bouldering is a kind of climbing"; it cannot tell that a photo shows either.

## Where it fits

| Need | Useful source | Verdict |
|---|---|---|
| Name a sight, park, trail or airfield near a photo | OurAirports, GeoNames, Overture or OpenStreetMap, Wikidata | adopt, as local copies |
| Hint for the image model ("runway 300 m away") | the same place index | test against labelled moments first |
| Stable ids, synonyms and translations for activities and scenes | Wikidata item ids | adopt as an optional field per entry |
| Ready-made activity hierarchy | KBpedia, Wikidata's subclass tree | reject; keep our two layers |
| Split moments and trips | place index (a new named place) | second signal beside time and scene |
| Recognise the activity | none | stays with the image models |

## KBpedia

58,000 concepts that join Wikipedia, Wikidata, schema.org, DBpedia, GeoNames and OpenCyc; CC BY 4.0.
- The last commit is from August 2020 (version 2.50). Its value is a clean upper structure for machine
  learning; the instances it points to live in Wikidata.
- Of 43 activity and scene words from our lists, an exact name exists for 24. Present: bush flying, hang
  gliding, skydiving, snowboarding, bouldering, backpacking. Missing: paragliding, paramotoring, backcountry
  skiing, splitboarding, bikepacking, stargazing, road trip, Diwali, mehndi, airstrip.
- Parents are logical, not useful for browsing: kayaking is under "animal locomotion", waterfall under "water",
  bush flying under "dangerous activity".

## Wikidata

CC0, live, multilingual, with ids that do not change. 
- On our first ten flying and snow words it has 9 (all but splitboarding); KBpedia has 4. The other words were
  not checked because the service limits requests.
- Its subclass tree is no better for browsing: snowboarding is a "boardsport", birthday matches a card
  game, camping matches a kind of football. Match by hand or with a model and a person's yes, never by name alone.
- The public query service timed out on broad queries, and must never receive a user's coordinates.

## Place data, tested on a sample of real moments

Local copies only: 63,000 runways (OurAirports), 1.2 million natural and cultural features (GeoNames), and
40,000 notable sights (a Wikidata extract). About two thirds of the sampled moments had a location.

- **Points work for small things.** A runway lay within 1 km of 3 of 6 moments of small planes on the
  ground, and of 3 of 88 other moments. At 5 km the hint is useless (4 of 6 against 30 of 88).
- **Points fail for large things.** A lake, glacier, park or canyon is stored as one point, often many
  kilometres from the shore or the trail. None of the lake, glacier and waterfall moments had its point within
  1-5 km. These need outlines (polygons), from OpenStreetMap or Overture. Not tested yet.
- **Near is not at.** Many moments are close to a church, museum or runway that is not their subject. So a place is
  a hint or a caption candidate, never a label by itself.

The samples are small; treat the numbers as direction, not accuracy.

## Rules

1. Look places up in a local database. Never send coordinates to a public service, and never download by
   a small area around a user's photos, since that reveals the area.
2. A place name sent to a model is more precise than the city already sent. It follows the same consent
   setting, and home, family homes and other private addresses are never looked up or named.
3. Keep for each place: source, id, name, kind, distance. Show it as "near", and let the user confirm.
4. Personal places (a favourite launch site or strip) are entered by the user and win over public data.

## Licences

| Source | Licence | Note |
|---|---|---|
| OurAirports | public domain | includes small, closed and seaplane fields |
| [OpenSkiMap](https://openskimap.org) | ODbL, from OpenStreetMap; part from skimap.org | 5,900 named ski areas in operation; downloaded by each installation, not in this repository |
| Wikidata | CC0 | |
| GeoNames | CC BY 4.0 | credit required |
| Overture places | mainly CDLA Permissive 2.0 | other Overture themes built on OpenStreetMap are ODbL |
| OpenStreetMap | ODbL | credit; share-alike on a published derived database |
| KBpedia | CC BY 4.0 | |

## Does it help a model recognise activities? Barely

80 labelled moments, the same model with and without the place layer (`prototype/almanac/places.py`):

| Model | Kind only | Names | Names and coordinates |
|---|---|---|---|
| GLM 5.3 Flash | | 0.00 | 0.00 |
| HY4 Flash | -0.01 | 0.00 | -0.01 |
| HY4.1 Flash | | | 0.00 |
| GPT-6 Luna | | +0.01 | +0.05 [0.00, 0.09] |

Change in activity agreement (0 to 1). One small gain among seven comparisons may be chance. The reference
answers partly started from suggestions made without the layer, which counts slightly against it.
**So: use the layer for titles, captions, search and trips; leave it optional for detection.**

## Lessons from reading the output

- Air crash and accident sites came back as "ruins". They are now filtered by name.
- Several private strips side by side all looked visited. Only the nearest counts, and only when standing at it.

Sources: [KBpedia guide](https://www.kbpedia.org/docs/how-to-use-the-knowledge-graph/),
[KBpedia repository](https://github.com/KBpedia/kbpedia), [OurAirports data](https://ourairports.com/data/),
[GeoNames export](https://download.geonames.org/export/dump/readme.txt),
[Overture licences](https://docs.overturemaps.org/attribution/),
[Wikidata sights extract](https://huggingface.co/datasets/Flightmussy/detourmap-places).
Related work: [event types from Wikidata, WACV 2021](https://openaccess.thecvf.com/content/WACV2021/papers/Muller-Budack_Ontology-Driven_Event_Type_Classification_in_Images_WACV_2021_paper.pdf).
