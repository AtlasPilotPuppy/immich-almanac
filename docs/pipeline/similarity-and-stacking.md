# Similarity and stacking

**In:** assets per owner, previews, CLIP embeddings (`smart_search`), faces, camera, time.
**Out:** `group_stack` rows, then `create_stack` changes.

Thresholds are starting points. Calibrate them on the gold set before the first publish.

**Built: RAW and finished picture of one shot** (`similarity/raw.py`). The same name before the first dot, one RAW and one not, taken within two seconds;
names with a time stamp need no second check. Camera numbers come round again, so a name alone is not enough. Albums, key pictures and quality questions
use the finished picture. If one version is held back as maybe private, so is the other, and a
person's word on one counts for both. "Keep private" wins over everything said before, and at once takes both out of proposals, covers and allowed sets.
The same goes for papers and screenshots.

Whoever wants it can have these shots stacked in Immich ("Library check" on the page): the finished picture on top, with their own key. Existing stacks,
deleted photos, and a favourite that would end up behind another stay untouched. Every stack is in the ledger and can be taken apart, unless a person
changed it since. The key then also needs `stack.create`, `stack.read`, `stack.delete` and `asset.update`, which Immich asks for on every stacked photo
and which could also edit details of photos. So only people who want stacks should get such a key.

For them the runner looks every minute, or as often as an admin chose (`pairs_every`), for photos that arrived within a day (`almanac.watch.pairs`), beside the builds and also when those are
switched off. A RAW file and its finished picture are stacked as soon as Immich has made previews of both. Bursts need the build, which compares pictures; a burst then
takes in the pairs made before, if nobody changed them (`almanac.publish.stacks`). A stack that a person took apart is not made again.

For the other passes, run a variant pass first: the same filename stem within 1 s (RAW+JPEG, edits), and camera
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

## Tried again, and old prints

- Before anything is grouped, the same view at least 95% alike within five minutes from one camera becomes one picture (`similarity/frames.py`). One
  frame stands for it on contact sheets, in albums and as key picture: the marked one, else the clearly sharper one, else the first. A looser limit
  would drop one in eight photos of a long trip, so it waits for people's own answers about bursts.
- These can be stacked in Immich too, as a choice of its own beside RAW and JPEG. When the choice changes, the stacks made before are taken apart first.
- Photos taken of old printed photographs are found with Immich's vectors (nearly all in one set). An album takes three from a day, marked
  ones first. They are no cover or key picture, make no big day, and nobody on a print counts as having been there. Writers are told that
  what is on them happened long before, and to keep it out of the title.
