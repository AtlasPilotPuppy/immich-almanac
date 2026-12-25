# Similarity and stacking

**In:** assets per owner, previews, CLIP embeddings (`smart_search`), faces, camera, time.
**Out:** `group_stack` rows, then `create_stack` changes.

Thresholds are starting points. Calibrate them on the gold set before the first publish.

Run a variant pass first: the same filename stem within 1 s (RAW+JPEG, edits), and camera
burst metadata (`asset_exif.autoStackId`). These are near-certain and need no image comparison.

| Pass | Candidates | Rule | Kind |
|---|---|---|---|
| 1 | same checksum | identical | `exact` |
| 2 | share a PDQ band | Hamming distance <= 31 of 256, PDQ quality >= 50 | `near_exact` |
| 3 | same camera, gap <= 10 s to the previous shot | cosine similarity >= 0.90 | `burst` |
| 4 | gap <= 3 min | cosine >= 0.93 and the same set of recognised faces | `scene` |

**LSH.** PDQ bits are split into 16 bands of 16 bits; two hashes within distance 15 must share a
band. To cover distance 31, also probe each band value with one bit flipped (then any pair within
31 is guaranteed to collide). Time-windowed passes compare directly and need no index.

**Merging.** Union-find over passes 1-4, but a time-based group may not span more than 2 minutes
from its first to its last shot, which stops a slow chain from swallowing a whole outing.

**Primary photo.** In order: a user's favourite or rating; most eyes open and faces sharp;
least blur; highest aesthetic score; largest resolution; a raw+JPEG pair prefers the JPEG/HEIC.

**Respect existing work.** Skip assets already in a stack. Never stack across owners. Live Photo
video parts are hidden assets and are not touched.
Stacked photos drop out of Immich's duplicate detection, so list exact duplicates for review there
before stacking them.

**Accept:** pairwise precision >= 0.98 and recall >= 0.85 on the gold set; a second run produces no
new changes. Precision matters more: a wrong stack hides a photo.
