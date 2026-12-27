# Quality gate

**State:** photos are measured and laid out for a person to judge (`python -m almanac quality`, then "Photo quality" on the page). **Albums and
print picks use quality and meaning together** (see "Quality and worth are two layers"); scores go into Immich as stars and tags where that is switched on; nothing is archived. Of a burst the first
frame counts, unless another is a favourite. Key pictures are chosen by the label models from 256 px tiles, which cannot show whether a photo is sharp. The "Tags" page shows what the server thinks of each photo and takes corrections: a photo a person
leaves out is in no album, one they call one of the best comes first, and a frame they choose stands for its picture.

## Good depends on the kind of photo
`contracts/quality.toml` lists twelve kinds, each with what good means and what has to be sharp:

| Sharp has to be | Kinds |
|---|---|
| the faces | portrait, group or party, candid |
| one part, the rest may be soft | sport, animal, food and detail, night, record |
| most of the frame | landscape, from the air, building or street |
| nothing: blur is no evidence | night sky |

The kind is found in two steps from Immich's CLIP vector: first whether people, an animal or neither is in it, then which kind. In one step a herd behind a fence
was "a group posing together". Recognised faces always mean people; their number and the exposure time decide the rest: a second or longer is the night sky or night.

## Ten dimensions, 0 to 10
`contracts/quality.toml` has the steps of the scale in words, and for each dimension what 0 and 10 look like, faults and strengths to click, and how much it weighs for each kind.
Where they come from: [what makes a photo good](../research/photo-judging.md).

| Part | Dimensions | Who can tell |
|---|---|---|
| craft | focus and sharpness, exposure and tones | the server, well |
| light | light, colour | the server measures facts, a person or a vision model judges |
| picture | composition and framing, background, subject | a person or a vision model |
| meaning | moment, story and feeling, originality | a person or a vision model |

**From the file:** camera, focal length, aperture, exposure time, ISO, megapixels and the largest good print, height of the sun, exposed longer than a hand holds still.
**From the pixels** (`almanac.quality`, on the 1440 px preview): sharpness of the sharpest parts, of most of the frame and of each face; clipped shadows and highlights, contrast, grain,
strength of colour and colour cast, size and brightness of faces, a face at the edge. `quality/facts.py` turns both into words.
**Technical score:** 0 to 10 from the pixels and the CLIP vector. On 300 public photos it had not seen it puts them in nearly the order people do (0.86). It is about craft only. There is none for the night
sky, nor with another CLIP model than the one it was learned with.

## Drafts to correct, not blank sheets
Ten photos of each kind, spread evenly from blurred to sharp, and thirty bursts. Two small vision models (`critics` in the settings) fill in everything a person is asked: the kind, one score, the
dimensions, faults and strengths. The person corrects what they see differently, or agrees with one key. In a burst the sharper frame is chosen beforehand.

- `python -m almanac quality --user NAME` lays the photos out, free and local. With `--draft` it sends them: a 768 px copy with nothing of the camera's in it, the measurements in words, and the
  scale, and the occasion: month, weekday and hour, the holiday if it was one, and the place as far as its owner lets models know. No names of people and no file name.
  The occasion may help with moment, story and subject, never with the craft. Only photos the person allowed on the page, for the providers the page named (`quality_task.allowed_*`; the go-ahead for contact
  sheets is another one). Never a photo held back or in a set somebody refused, nor one whose owner did not consent. All of it is looked up again just before each photo is sent.
- The two are averaged. Marks count when both name them. If they see different kinds, the server's own guess stays.
- **What a correction does:** the average difference between a person and the drafts is added to every later draft, for the score and for each dimension by itself. After four corrections half of it counts, after
  twelve three quarters (`ask.shift`). The models' own words are kept, so that what they said and what the person said can be compared.
- A go-ahead names the providers and what is sent (`allowed_what`). When more is sent than before, it has to be given again. Tags that people added are never sent, and the strictest
  place setting of everybody concerned is read again before each photo.
- Only a change of the number that was shown moves later drafts (`shown`). Agreeing never does, or rounding alone would push the drafts further with every answer.
- What a photo expresses (`feeling`, 0 to 10, and words such as funny, affection, smiles) is asked apart from its quality, and never changes the score.
  The words are only what anybody can see in a picture. A first list with moods ("peace and quiet", "so typical of them") was a catch-all: on 36 public photos the two
  critics agreed on the number at 0.65; with the present list and a sentence for every number at 0.80, with a word in common on 94%. It hardly follows the light (0.19). A free guess
  from Immich's own vectors named a word that either critic used on 44% only, so it is not shown.
- A draft pulls towards itself. Agreement on corrected drafts therefore looks better than it is; whether the server may pick on its own has to be shown on photos scored without a draft.

How the critics compare with people, on 120 public photos (rank correlation; technical on 40 of KonIQ-10k, the rest on 80 of AADB):

| | technical | overall | light | colour | subject | composition | USD for 1,000 photos |
|---|---|---|---|---|---|---|---|
| glm-5p3-flash | 0.65 | 0.65 | 0.42 | 0.49 | 0.45 | 0.24 | 0.60 |
| hy4-flash | 0.83 | 0.61 | 0.35 | 0.39 | 0.57 | 0.18 | 0.28 |
| gpt-6-luna | 0.80 | 0.57 | 0.34 | 0.46 | 0.53 | 0.16 | 0.55 |
| **glm and hy4, averaged** | 0.77 | **0.69** | 0.42 | 0.48 | 0.55 | 0.22 | 0.88 |
| all three | 0.84 | 0.68 | 0.43 | 0.49 | 0.57 | 0.22 | 1.43 |

gpt-6.1-terra was tried on 50 of them: 0.69 overall, where glm alone had 0.79 on the same photos, at eight times the price. Composition stays the weak spot of all of them.

## Next
1. Compare the answers with drafts and measurements for each kind, and learn from both, tested on answers it has not seen.
2. The best frame of a burst instead of the first, when the choice agrees with people clearly more often than the first frame does.
3. Only then ratings, key pictures and archive proposals. A paid model is asked only where the head is unsure and only if it beats it.

**In:** previews, CLIP embeddings, faces, OCR, EXIF. **Out:** `asset_feature`, rating 1 and archive
proposals. Licences, methods and failure modes: research/quality-signals.md.

## Signals, in build order
1. Blur (Laplacian variance, tiles and face crops) and exposure.
2. PDQ hash (shared with stacking).
3. Screenshot, document, receipt: EXIF, OCR layout and CLIP zero-shot votes.
4. Small learned heads on Immich's CLIP vectors for quality and highlight-worthiness
   (research/model-selection.md). The public LAION aesthetic head measured near chance: not used.
5. Later: composition, closed eyes (rank within a stack only), photo-of-photo.

Zero-shot prompts and learned heads depend on the CLIP model. Read the model name from the
instance and disable what does not match it.

## Decision rules
- Blur thresholds are relative to the owner's library (start: 10th percentile), never absolute.
- **Archive proposal** needs two independent signals, for example very blurred and near black, or
  screenshot by both metadata and OCR layout with no faces.
- Never propose: favourites, rated photos, stacked photos, the only shot of a moment, the only
  photo of a named person in that period.
- Missing or corrupt preview: skip and report. It is not evidence of a bad photo.

## Rollout
The first run per user publishes a "Proposed archive" album and archives nothing. Archiving starts
after the owner or admin has looked at it and precision on the sample is at least 0.99.

## Quality and worth are two layers

A weak photo can matter: everybody on one sofa, two dogs asleep in bad light. The quality score stays what it is. A second layer (`almanac/worth.py`,
`contracts/worth.toml`) gives points for who is on it, what day it was, what was going on and what the photo expresses:

| Reason | Points | From |
|---|---|---|
| Family who do not live there | 2 | relations on the setup page and recognised faces; accounts are matched to faces by first name |
| Named people; three or more of them together | 1 each | recognised faces |
| Birthday of somebody on it | 2 | Immich |
| A kept day, and the photos look like it | 2 | calendar and local tagger |
| Celebration or ceremony | 2 | labels two models agree on, or a person's |
| Big occasion of its trip | 2 | the judge's weight |
| On a trip | 1 | trips; alone it lifts nothing |
| What it expresses | 1 from 6, 2 from 7 | a person, or the critics' draft |

At most 3 points count. They make the **album score**, a second score: quality plus 0.5, 1 or 2 for one, two or three points. An album takes photos from an album score
of 6. A quality below 4 is never lifted, with one exception: a priceless photo (feeling 8 or more, or 4 points of reasons before the cap)
is in from quality 2, however grainy. Every group picture has 2 points: it is taken for the people. How prints are picked: [print and frame](print-and-frame.md).
Who somebody is counts only in a person's own photos and only for that person. All of it is worked out on the server; no reason is sent to a model.
**What goes into an album** (`almanac.choose`, on every update): a person's own choice first; then photos from the album score above; of two views
alike on one occasion only the better; and the best photo of an occasion of four or more that would otherwise be missing. Papers and records need
the quality themselves. What stays out is listed on the Trips page and can be put back. Photos nobody could judge are in.
**Why a photo stayed out** (`almanac.left`) is worked out when the page asks, not stored: left out by hand, below the line, a sign or paper, or a better one
of the same view is in, and which one. Another photo can take its place. If that is a frame of the same shot, it stands for the shot from then on.

Checked against about a hundred answers of one person: quality alone gives their choice in 89%, both together in 93%. The points for group pictures were
set with these same answers, so new ones will agree a little less. Where nobody scored a photo the server guesses its quality from the craft
score: right in about 76%, against 91% for the drafts of the vision models. So albums get clearly better once a trip was scored.
