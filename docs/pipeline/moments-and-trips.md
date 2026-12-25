# Moments, events and trips

**In:** assets (after stacking), location, faces. **Out:** `moment`, `event`, `trip`, albums.

## Moments (per owner)

Walk assets by local time. Start a new moment when any holds:
- gap > 3 h;
- gap > 45 min and no shared recognised face;
- distance > 2 km and gap > 10 min;
- the local day changes and gap > 90 min;
- **the scene changes:** gap >= 10 min, at least two photos on each side, and the mean CLIP embeddings
  of the photos before and after (within the moment so far) have cosine similarity < 0.65. Apply again
  to each half. Time alone merges unrelated things done close together, such as photographing an
  object at home and then an outing.

The scene rule's numbers are starting values. They come from one merge a person confirmed (similarity
0.55, gap 13 min, the lowest similarity in a 127-moment sample). Pairs with similarity 0.65-0.75 also
include real single occasions that move indoors or outdoors, so calibrate on moments people split or
left whole. When only the similarity or only the gap qualifies, keep the moment and offer the split in
the UI.

Exclude from moments: screenshots, documents, forwarded media and suspected scans of old photos.
Received or saved pictures are found by file name (`-WA1234`, `Screenshot...`) or by having no camera
make in a moment where most photos have one. Say why a photo was left out and let the user put it
back. Never apply the no-camera rule to a moment whose photos mostly lack camera details.

Family events merge several owners, so keep more than one moment open: an asset joins the most
recent open moment it fits, else starts a new one. Missing location never splits on its own. These
rules start stricter in time than immich-memories (10 min and 2 km, see research/prior-art.md);
calibrate both sets on the gold set.

## Missing location

Only part of a library carries GPS. For an asset without it, borrow from, in order: the same
owner's nearest shot within 30 min; another family member's shot within 30 min whose faces overlap.
Store in `inferred_location` with the source; never write it into EXIF.

## Home

Per owner and per calendar year: the ~5 km cell seen on the most distinct days. A change of cell
lasting more than 60 days is a move, not a trip. Allow the user to correct it.

## Trips

Consecutive moments more than 50 km from home, spanning at least one night. Bridge gaps without
location if the days on both sides are away; split when more than 2 calendar days are missing.
Start from `trip_detection.py` in immich-memories (MIT, research/prior-art.md).

## Family events

Moments from different owners merge into an `event` when their times overlap or are within 30 min
and they share a place (< 1 km) or recognised people. An event becomes a shared album only if
family sharing is enabled (see security-privacy.md). Album owner: the contributor with most photos.

## Publishing

An album per trip, and per moment rated significant. Not one album per moment: that would bury the
user's own albums. Album titles come from place and date until a model supplies a better one.

**Accept:** moment boundaries agree with the gold set (boundary F1 >= 0.8); every trip on a
hand-written list for one user is found; no trip inside the home cell.
