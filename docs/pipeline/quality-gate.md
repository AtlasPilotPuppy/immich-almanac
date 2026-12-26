# Quality gate

**State:** photos are measured and laid out for a person to judge (`python -m almanac quality`, then "Photo quality" on the page). **Nothing is picked
or rejected by quality yet.** Albums keep every photo that is not private, received or a paper, and of a burst the first frame, unless another is a
favourite. A score above 5 given by a person moves a photo forward. Key pictures are chosen by the label models from 256 px tiles, which cannot show whether a photo is sharp. The "Tags" page shows what the server thinks of each photo and takes corrections: a photo a person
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

## What a person is asked
Ten photos of each kind, spread evenly from blurred to sharp, and thirty bursts. For each photo the kind (suggested), one score and what it is good for: print or frame, album, just keep, leave out.
The dimensions are optional. What the camera wrote is shown at once; what was measured only after the score, so that it does not sway it. For a burst: which frames to keep.

## Next
1. Compare the answers with the measurements for each kind, and learn an overall score from them, tested on answers it has not seen.
   For composition, moment and story try a vision model with the same scale in words, on allowed photos, and keep it only if it agrees with the answers.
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
