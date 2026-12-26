# Quality gate

**State:** photos are measured and laid out for a person to judge (`python -m almanac quality`, then "Photo quality" on the page). **Nothing is picked
or rejected by quality yet.** Albums keep every photo that is not private, received or a paper, and of a burst the first frame, unless another is a
favourite. Key pictures are chosen by the label models from 256 px tiles, which cannot show whether a photo is sharp. The "Tags" page shows what the server thinks of each photo and takes corrections: a photo a person
leaves out is in no album, one they call one of the best comes first, and a frame they choose stands for its picture.

## Good depends on the kind of photo
`contracts/quality.toml` lists twelve kinds, each with what good means and what has to be sharp:

| Sharp has to be | Kinds |
|---|---|
| the faces | portrait, group or party, candid |
| one part, the rest may be soft | sport, animal, food and detail, night, record |
| most of the frame | landscape, from the air, building or street |
| nothing: blur is no evidence | night sky |

The kind comes from Immich's CLIP vector, the number of faces, and the exposure time where the file has one: a second or longer is the night sky or
night. Measured on the 1440 px preview (`almanac.quality`): sharpness of the sharpest parts, of most of the frame and of each face at one size, and
light. On 300 public photos rated by people (KonIQ-10k) the sharpest parts alone rank them at 0.65 and find the worst fifth with AUC 0.83; with a
head on the CLIP vectors it was 0.84 and 0.94. Photos are only compared within their kind.

## What a person is asked
Ten photos of each kind, spread evenly from blurred to sharp, and thirty bursts. The kind is suggested; the server's idea of the sharpness is not told.
Questions: sharp where it should be, or blurred on purpose; a clear subject; the light; and leave out, keep, album or one of the best. For a burst: which
frames to keep.

## Next
1. Compare the answers with the measurements for each kind, and train the small head on them, tested on answers it has not seen.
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
