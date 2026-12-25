# Prior art

Read from shallow clones on 2026-12-25. Nothing was built or run, so every
statement about behaviour comes from reading the source. Commit hashes pin what
was read. Items marked **unverified** were not confirmed in code.

**Reuse rule.** MIT, BSD and Apache code may be copied with its notice. GPL and
AGPL projects supply ideas only: do not copy code, constants tables or prompts.

| Project | Commit | Licence | We take |
|---|---|---|---|
| [immich-winnow](https://github.com/RobertCoop/immich-winnow) | `f70933b` | MIT | Ranking maths, judging design, write-back pattern, burst grouping |
| [immich-memories](https://github.com/sam-dumont/immich-memories) | `8476001` | MIT | Trip and moment rules; optional video renderer |
| [LibrePhotos](https://github.com/LibrePhotos/librephotos) | `c7a6a9e` | MIT | Event grouping, burst rules, pHash pairing |
| [immich-stack](https://github.com/Majorfi/immich-stack) | `86ec12d` | MIT | File-variant stacking and parent promotion |
| [immich-deduper](https://github.com/RazgrizHsu/immich-deduper) | `d47c294` | **GPL-3.0** | Ideas only |
| [PhotoPrism](https://github.com/photoprism/photoprism) | `6b5bce4` | **AGPL-3.0** (`LICENSE`; GitHub reports "Other") | Ideas only |
| [immich-trip-albums](https://github.com/sophie4869/immich-trip-albums) | `44de3d6` | MIT | Trip boundary model, idempotent album marker |

## immich-winnow

LLM culling over the Immich REST API, using Claude models.

### Ranking (`src/winnow/ranking.py`, pure standard library)

- **Best-worst set design** (`build_bws_sets`): each candidate appears
  `appearances=4` times in sets of up to `set_size=8`. Each pass shuffles the
  ids with a fixed seed and cuts them into chunks whose sizes differ by at most
  one and are never below 2.
- **Verdict expansion** (`bws_to_pairs`): "best" beats every other member and
  every other member beats "worst", giving `2(k-1)-1` pairs from one call.
- **Bradley-Terry fit** (`bradley_terry`): minorise-maximise iteration, up to
  500 sweeps, tolerance `1e-8`, `prior=0.5` pseudo-wins and pseudo-losses
  against an average opponent (keeps undefeated photos finite), strengths
  normalised to geometric mean 1. A tie counts as half a win each.
- **Swiss pairing** (`swiss_pairs`): adjacent by score, never a rematch.
- **Star bands** (`star_bands`, `pipeline/finals.py`): 5 stars for the top
  `five_star_fraction=0.05` of scored candidates, 4 stars for the next
  `four_star_fraction=0.15`.

### Judging (`src/winnow/judge.py`, `pipeline/{triage,rank,finals}.py`)

- Three tiers, set in `config.py`: triage (small model, one call per photo or
  burst), best-worst sets (mid model), finals (large model).
- Triage returns category (photo, screenshot, document, meme, other), verdict
  (reject, neutral, candidate), a 0-10 technical score and a confidence. Only
  **high-confidence** rejects and non-photos are acted on
  (`triage.py::_bucket_for`). Candidates need a score of at least 8.
- **Swap-order judging** (`finals.py::judge_pair_twice`): each pair is judged
  twice with positions swapped. Disagreement is treated as position bias and
  recorded as a tie. Finals pool `max(50, 2 x five-star target)`, 3 rounds.
- **Anchors** (`rank.py::cap_candidates`): on incremental runs every new photo
  is scored, mixed with veterans spread evenly across the existing ranking so
  old and new scores stay on one scale.
- Five stars are sticky unless demotion is explicitly allowed.
- Images are re-encoded to a 768px JPEG (quality 82), which strips EXIF
  (`images.py::prepare_image`).

### Write-back (`pipeline/writeback.py`, `immich.py`)

- Plan, then apply; apply defaults to a dry run. Applied state is recorded in a
  local SQLite ledger so re-runs resume.
- Operations: reject = `rating=-1` + `visibility=archive` + tag; non-photo =
  archive + tag; burst = `POST /stacks` with the winner first; stars = rating
  (5 also favourites); captions only into an empty description; album roll-up.
- "Reversible" means every change can be undone by hand in the Immich UI.
  Nothing is deleted. We found **no undo command** in `cli.py`, and the plan
  does not record previous values.
- A source comment says Immich 3.1 silently drops `rating=-1`. Behaviour on
  Immich 4.0.0 is **unverified**.

### Bursts (`src/winnow/bursts.py`, `images.py`)

Sort by `(camera make|model, time, id)`. Chain a frame onto the previous one
when the camera matches, the gap is at most `10 s`, and the 64-bit dHash
differs by at most `26` bits (time alone decides if a hash is missing). Split
chains longer than `10`; drop singletons. Then union-find with Immich's
duplicate groups (`GET /duplicates`), re-capped at 10.

Limits: only consecutive frames are compared, so a chain can drift; two cameras
at one event never merge; slicing at 10 can strand a single frame.

### Why it does not scale

Every photo costs a hosted-LLM triage call, every candidate costs about a
further half call in best-worst sets (4 appearances / 8 per set), and the
finals cost two large-model calls per pair. It works per API key, so one user
at a time.

**Take:** `ranking.py` (port directly, with attribution), swap-order judging,
anchor capping, plan/apply ledger, conservative confidence gate. **Change:** run
local filters before any model call; store prior values for a real undo; use
multi-index hashing instead of consecutive-frame chains.

## immich-memories

Makes memory films from Immich. Paths below are under `src/immich_memories/`.

### Trips (`analysis/places/trip_detection.py`)

1. Keep GPS assets at least `50 km` (haversine) from a configured home.
2. Sort by creation time; split where the **local calendar date** gap exceeds
   `max_gap_days=2`.
3. Keep groups spanning at least `min_duration_days=2` (end date minus start
   date).
4. Name from EXIF place fields: under `25 km` spread use the town, else the
   region. Online reverse geocoding is off by default.

`analysis/sources/album_trip.py` treats an album as a trip when exactly one
trip holds a required share (`COVERING_SHARE`) of its pictures. Defaults are in
`config/models/automation.py`.

### Moments (`analysis/corpus/moment_grouping.py`)

Single pass in time order. An asset joins the **most recent still-open** moment
whose last asset is within `10 min` and whose last GPS point is within
`2000 m`; otherwise it opens a new one. Missing GPS does not split. Several
moments stay open at once, so two people in different places give two parallel
moments instead of one interleaved one. An "episode" uses a 90-minute window.
The module also drops received media (screenshots, forwards) before grouping.

### Scoring

There is no single photo quality score.

- `analysis/preparation/pixels.py`: on a 400px copy re-encoded as JPEG 85,
  Laplacian variance, mean, standard deviation, fraction below 30 and above
  225. The soft threshold is the library's own **10th percentile** of
  sharpness, recomputed when the library grows 5%.
- `analysis/stories/rule_quality.py::representative_key`: lexicographic order:
  favourite, previously chosen, moving, known people, how well the named person
  is framed, pixel warning, people in frame, distance from burst middle, time.
- `analysis/corpus/asset_merit.py`: favourite is a sort key, never a weighted
  term, so technical signals cannot outvote the owner.
- `photos/burst_dedup.py`: 64-bit average hash, within `300 s` and at most `8`
  bits. `selection/lookalike.py` uses `10` bits within one story or day.
  `selection/final_hash_review.py` treats cosine similarity of at least `0.65`
  between "scene prints" as one scene, within 14 days (2 days if both are
  favourites, 10 minutes on the same day).
- `triage/`: linear heads on a PCA of DINOv2-small features (ONNX), including
  screen, frame kind and finger-over-lens. See
  `triage/bundled_heads/*.md` for training data and provenance.
- `automation/candidate_scorer.py` ranks **which film to make**, not photos.

### Can it render a video from an album or an asset list?

- **Album: yes.** `generate --from-album <name or id>` makes the album the whole
  candidate pool (`cli/_album_generation.py`, `analysis/sources/album.py`). It
  rejects date and person filters. Add `--subject "..."` to hold pictures to a
  topic (needs a model reader). An album that is one trip renders as a trip.
- **Asset list: no direct flag found.** `--include <asset id>` (repeatable)
  forces pictures into a cut chosen from another pool. So to render an exact
  list, create an Immich album from it and pass `--from-album`.
- The editor still selects and trims from the album; it is not guaranteed to
  show every asset. Whether archived assets are returned for an album is
  **unverified**.

**Take:** moment grouping (parallel open moments) and trip rules; its
library-relative sharpness threshold; favourite-first ordering. For replays,
hand it an album and do not write our own renderer.

## LibrePhotos

Paths under `apps/backend/api/`.

- **Event albums** (`albums/auto_albums.py`): sort by EXIF time; start a new
  event when the gap is `36 h` or more; keep groups of 2 or more. No place or
  content signal. An album is identified by the photos it holds, so re-runs
  update it and merge albums that new imports have bridged. Titles
  (`models/album_auto.py`) are built from weekday or span, top people and top
  places.
- **Visual duplicates** (`duplicates/perceptual_hash.py`, `detection.py`):
  64-bit DCT pHash, Hamming distance at most `10`. All pairs are compared with
  blocked numpy XOR and popcount, then union-find. The `BKTree` is now only a
  fallback for hashes that are not 64-bit. All-pairs is quadratic.
- **Burst rules** (`stacks/burst_rules.py`, `stacks/detection.py`): hard rules,
  on by default: EXIF burst mode or continuous drive, maker-note sequence
  number, burst filename patterns. Soft rules, off by default: same camera
  within `2000 ms`; consecutive pHash distance at most `15`. Camera bodies are
  split by serial number.

**Take:** hard EXIF burst evidence as a first stacking pass; identify an event
by membership, not by timestamp. Reading maker notes needs the original files,
not just Immich's EXIF table (**unverified** which tags Immich keeps).

## immich-stack

Go tool that stacks files of the same shot (`pkg/stacker/`,
`pkg/utils/constants.go`).

- Default criteria: same original filename up to `~` or `.`, **and**
  `localDateTime` within `1000 ms`. Time-bucketed groups are then merged by a
  sliding window over consecutive assets.
- Parent choice: filename substrings `cover,edit,crop,hdr,biggestNumber`, then
  extension order `.jpg,.png,.jpeg,.heic,.dng`.
- Optional nested AND/OR/NOT criteria with regex. Flags control replacing
  existing stacks and dry runs.

It does no image comparison. **Take:** the variant pass (RAW+JPEG, edits) and
promotion order, run before visual stacking; respect existing stacks by default.

## immich-deduper (GPL-3.0, ideas only)

Python web app reading Immich's database and files.

- Its own features from torchvision ResNet152 with average pooling
  (`src/imgs.py`), stored in Qdrant (`src/db/vecs.py`).
- Search by cosine score, default minimum `0.93` (`src/dto.py`), then
  breadth-first expansion through neighbours of neighbours up to `200` items
  (`src/db/sim.py`).
- Keeper auto-selection by user-weighted criteria: capture time, EXIF richness,
  filename length, file size, dimensions.

**Idea:** expose keeper criteria as weights. **Avoid:** unbounded transitive
chaining (it needed a cap) and a second embedding plus vector store when Immich
already stores CLIP vectors.

## PhotoPrism (AGPL-3.0, ideas only)

`internal/photoprism/moments.go` and `internal/entity/query/moments.go` make
albums from SQL aggregates, not clustering:

- Threshold `floor(log2(number of items)) + 1`, minimum 3.
- Month albums; country-by-year albums (threshold); state albums (at least 1);
  category albums from a fixed label-to-heading map (threshold). Only items with
  `quality >= 3` count.
- Albums are saved **search filters**, so membership stays current. Deleted
  albums are not recreated.

Its stacking (`internal/entity/photo_merge.go`) is exact metadata: same capture
time, location cell and camera serial, or same unique id, or same path and name.

**Idea:** a threshold that grows with library size; never recreate what a user
deleted. Immich albums are static, so we must refresh membership ourselves.

## immich-trip-albums

Paths under `trip_albums/`.

1. **Classify** (`classify.py`): home by city or state name, else by distance
   (`HOME_RADIUS_KM=25`); no location is skipped, as are screenshots with no
   location.
2. **Cut** (`cluster.py`): split adjacent away assets when the gap is at least
   `GAP_MIN_DAYS=1.5` or the country changes.
3. **Resolve**: a gap of at least `GAP_MAX_DAYS=6` is a hard split. Other
   boundaries get a merge/split verdict: split when the gap is at least
   `TRIP_GAP_FALLBACK_DAYS=4` (`planner.py`). The verdict has an LLM-shaped
   schema, but the code read applies only this deterministic fallback.
4. **Name** (`naming.py`): top two cities plus month and year. The trip key is
   the id of the earliest asset.
5. **Apply** (`apply.py`): a marker in the album description holds the key;
   overlapping but mismatched albums are reported, not duplicated.

**Take:** hard versus soft boundaries (soft ones are a cheap place to ask a
small model later), the description marker, dry-run default.

## What Almanac still has to build

None of the projects above, as read, combines: stacking over stored CLIP
vectors with sub-quadratic candidate search; local quality gating before any
model call; all-users operation from the database; and reversible write-back
with stored prior state.
