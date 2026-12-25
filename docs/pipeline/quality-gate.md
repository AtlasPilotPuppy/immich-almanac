# Quality gate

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
