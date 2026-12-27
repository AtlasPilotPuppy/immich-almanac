# Quality signals

Local, CPU-only signals that run before any LLM call. Licences were checked on
2026-12-25 against repositories and model pages; **unverified** marks what was
not confirmed. Nothing was benchmarked: **every CPU cost below is an estimate**
for one modern desktop core on a 1440px Immich preview, excluding preview read
and JPEG decode (estimate: 10-30 ms, paid once and shared by all signals).

Policy: code and weights must both allow commercial use. A signal only **flags**
until it has been measured on an evaluation set. Favourites and user ratings are
never overridden.

## Inputs Immich already provides

- `smart_search.embedding`: CLIP `ViT-B-32__openai`, 512d, with an HNSW cosine
  index (`server/src/schema/tables/smart-search.table.ts`). Normalise to unit
  length before use rather than assuming it is stored that way.
- `asset_face`: bounding boxes and the image size they refer to. No eye
  landmarks.
- `asset_ocr`: per-line quadrilaterals (0-1 coordinates), detection and text
  scores, text. Available only where OCR jobs have run.
- EXIF: make, model, capture time, dimensions.
- The ML service also serves the matching CLIP **text** encoder, so zero-shot
  prompts cost one text encoding each, then a dot product per image.

Note: Immich's default face models come from InsightFace, whose pretrained
models are for
[non-commercial research only](https://github.com/deepinsight/insightface#license).
Almanac reads the boxes Immich produced; it must not ship or load those weights.

## Summary

| Signal | Method | Code / weights licence | CPU per image (estimate) | Phase |
|---|---|---|---|---|
| Blur | Laplacian variance, tiles and faces | Apache-2.0 / none | 5-15 ms | first |
| Exposure | Histogram statistics | Apache-2.0 or BSD / none | 2-5 ms | first |
| Near-duplicates | PDQ + multi-index hashing | MIT + BSD / none | 5-20 ms | first |
| Screenshot, document | EXIF, OCR, CLIP zero-shot | own + MIT | under 1 ms | first |
| Aesthetic | LAION linear head, ViT-B/32 | MIT / MIT repo | under 0.1 ms | dropped: no better than chance, see [model selection](model-selection.md) |
| Composition | Face boxes, saliency | Apache-2.0 | 0-50 ms | later |
| Closed eyes | MediaPipe blendshapes | Apache-2.0 / Apache-2.0 | 10-30 ms per face | later |
| Photo of photo, scan | Heuristics + CLIP, quad detection | own, Apache-2.0 | 5-30 ms | later |

## Blur and sharpness

- **Method:** greyscale at a fixed working size; variance of the Laplacian over
  the frame and over a grid (take the upper percentile, so a sharp subject on a
  soft background passes); again on each face box, resized to a fixed size.
  Threshold relative to the library (for example its 10th percentile, as
  [immich-memories](https://github.com/sam-dumont/immich-memories) does in
  `analysis/preparation/pixels.py`, MIT), not an absolute number.
- **Library:** [OpenCV](https://github.com/opencv/opencv), Apache-2.0. No
  weights.
- **Failures:** low-texture scenes (sky, fog, snow, smooth skin) read as blurry;
  high ISO noise and over-sharpening read as sharp; portrait-mode and shallow
  depth of field; deliberate panning; previews hide slight focus misses that
  only the original shows. Very small faces give meaningless values.

## Exposure

- **Method:** mean and standard deviation of luma, fraction of pixels near
  black and near white, on the frame and on face crops (backlit faces).
- **Library:** OpenCV (Apache-2.0) or
  [scikit-image](https://github.com/scikit-image/scikit-image) (mainly BSD-3; see
  its `LICENSE.txt`). numpy alone suffices.
- **Failures:** night, concerts, silhouettes, snow and high-key portraits are
  intentional. HDR phone processing hides real clipping. Flag only extremes
  where nearly the whole frame has no detail.

## Closed eyes

- **Preferred:** MediaPipe Face Landmarker on a padded crop of each Immich face
  box; use the `eyeBlinkLeft`/`eyeBlinkRight` blendshapes.
  Code: [Apache-2.0](https://github.com/google-ai-edge/mediapipe). Weights:
  [model page](https://huggingface.co/litert-community/MediaPipe-FaceLandmarker)
  states Apache-2.0, citing Google's model-card PDFs.
- **Alternative:** [OCEC](https://github.com/PINTO0309/OCEC), a 112 KB to 6 MB
  open/closed classifier (author reports F1 about 0.99 and under 1 ms per eye).
  Repository MIT. It needs a separate eye detector, and the provenance and
  licence of its training images are **unverified**.
- **Failures:** sunglasses, hair, profile or downward faces, small faces,
  laughing or squinting, sleeping babies (a keeper), pets. Use only to rank
  within a stack ("another frame has eyes open"), never to reject alone. The
  blink threshold must be tuned; the estimate assumes crops under 512px.

## Screenshot, document and receipt

Three votes, cheapest first:

1. **Metadata:** no camera make/model, PNG, dimensions matching common device
   screens, filename or path containing "screenshot".
2. **OCR layout:** from `asset_ocr`, the summed quadrilateral area, line count
   and alignment. Dense aligned text suggests a document or receipt.
3. **CLIP zero-shot:** compare the stored embedding with prompts for each class
   and for ordinary photographs; softmax over the set
   ([CLIP](https://github.com/openai/CLIP), MIT). A small linear probe trained
   on labelled examples is the upgrade path.

No suitable ready-made permissive model was confirmed. A short search found
rule-based packages and a screenshot classifier whose licence was not stated.

**Failures:** messaging apps strip EXIF, so a forwarded family photo looks like
a screenshot on metadata alone; signs, menus and whiteboards in a real scene;
children's drawings and certificates that the owner wants. Metadata alone must
never decide.

## Photo of a photo and scan detection

- **Method:** candidate flags only, feeding date correction and review:
  - CLIP zero-shot prompts ("a photo of an old printed photograph", "a scanned
    photograph", "a photo of a screen").
  - Quadrilateral or border detection with OpenCV contours (Apache-2.0): a large
    inner rectangle, white print border, glare.
  - Scanner or scanning-app values in EXIF make, model or software.
  - Screen recapture: moiré peaks in the FFT.
  - Clusters of many such items captured in one session, suggesting a
    digitisation batch whose capture dates are wrong.
- **Optional:** [DocAligner](https://github.com/DocsaidLab/DocAligner) for
  corner finding (repository Apache-2.0; weight terms **unverified**). It is
  trained for documents, not prints.
- No open recapture-detection weights under a permissive licence were found.
- **Failures:** framed pictures on a wall, televisions and monitors in a room,
  windows and doorways; full-bleed flatbed scans look like ordinary photos.

## Subject placement and rule of thirds

- **Method:** with faces, score the distance from the main face centre (or eye
  line, approximated from the box) to the nearest third line or intersection,
  face area share, and faces cut by the frame edge. No model needed.
- **Without faces:** OpenCV spectral-residual saliency
  ([opencv_contrib](https://github.com/opencv/opencv_contrib), Apache-2.0), or
  [U-2-Net](https://github.com/xuebinqin/U-2-Net) small (code Apache-2.0; its
  training-data terms are **unverified**).
- **If eye points are needed:**
  [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)
  (MIT, including the model directory's licence; training-data terms
  **unverified**).
- **Failures:** centred and symmetrical compositions are often good; groups have
  no single subject; saliency picks high-contrast background. Weak tiebreaker
  only.

## Aesthetic score from existing embeddings

- **It exists:** [LAION-AI/aesthetic-predictor](https://github.com/LAION-AI/aesthetic-predictor)
  ships `sa_0_4_vit_b_32_linear.pth` (about 3 KB), loaded as
  `nn.Linear(512, 1)` on a normalised embedding. Repository licence **MIT**.
- **Which CLIP weights:** use **OpenAI**, not LAION-trained OpenCLIP weights.
  The evidence is indirect: the notebook loads `pretrained='openai'` (for
  L/14), and LAION's
  [clip-retrieval](https://github.com/rom1504/clip-retrieval) maps the OpenAI
  model name `ViT-B/32` to `vit_b_32`. So it should fit Immich's
  `ViT-B-32__openai`. Embeddings from `laion2b` B/32 models are a different
  space and would give meaningless scores.
- **To verify before relying on it:** that Immich's ONNX export matches the
  OpenAI embeddings (same preprocessing and activation); score a few images both
  ways.
- **Training data:** undocumented for the B/32 file. A maintainer's
  [answer](https://github.com/LAION-AI/aesthetic-predictor/issues/1) describes
  `sa_0_4` as a linear model on **L/14** embeddings trained on about 4,000
  Simulacra Aesthetic Captions ratings
  ([SAC](https://github.com/JD-P/simulacra-aesthetic-captions), whose README
  dedicates the data to CC0). SAC rates AI-generated images.
- **Loading:** a `.pth` is a pickle. Convert once to a plain array, loading with
  `weights_only=True`, and pin the file hash.
- **Cost:** one 512-element dot product.
- **Failures:** prefers saturated, dramatic, art-like images; undervalues candid
  family moments; says little about focus. Rank within comparable photos only;
  never reject on it.
- **Not used:** [improved-aesthetic-predictor](https://github.com/christophschuhmann/improved-aesthetic-predictor)
  (Apache-2.0) is L/14 only, so it would need a second embedding pass. A
  zero-shot "good photo" versus "bad photo" prompt pair (the CLIP-IQA idea, also
  in Apache-2.0
  [torchmetrics](https://github.com/Lightning-AI/torchmetrics)) is a second
  cheap score; write our own prompts and code.

## Near-duplicate hashing

- **Method:** 256-bit [PDQ](https://github.com/facebook/ThreatExchange/tree/main/pdq)
  on the preview, via
  [pdqhash](https://github.com/faustomorales/pdqhash-python) (bindings MIT, PDQ
  reference code BSD). Discard hashes with quality 49 or lower. PDQ's README
  suggests matching at Hamming distance 31 or less.
- **Candidate search:** multi-index (banded) hashing: 16 bands of 16 bits. By
  pigeonhole, two hashes within distance 31 differ by at most 1 bit in some
  band, so probe each band value and its 16 one-bit neighbours (272 lookups),
  then verify with a full popcount. This is exact for that threshold. See
  ThreatExchange
  [README-MIH](https://github.com/facebook/ThreatExchange/blob/main/pdq/README-MIH.md).
  Exact-band matching without neighbour probes guarantees only distance 15.
- **Role:** 31 bits finds re-encodes, resizes and near-identical frames. It does
  not find the same scene reframed: combine with time, place and CLIP cosine.
- **Failures:** flat images (low quality value), rotations and mirrors (use
  dihedral hashes if wanted), crops, and screenshots sharing a template.
- **Fallback:** [imagehash](https://github.com/JohannesBuchner/imagehash)
  (BSD-2) for 64-bit pHash or dHash.

## Excluded on licence

| Project | Reason |
|---|---|
| [IQA-PyTorch (pyiqa)](https://github.com/chaofengc/IQA-PyTorch) | `LICENSE` is PolyForm Noncommercial 1.0.0 |
| [CLIP-IQA official code](https://github.com/IceClear/CLIP-IQA) | S-Lab, non-commercial |
| [InsightFace pretrained models](https://github.com/deepinsight/insightface#license) | Non-commercial research only |

## Before any signal hides a photo

Label a sample covering the failure cases above, measure precision per signal,
and enable rejection only for combinations with very high precision. Keep the
raw values so thresholds can change without recomputing.
