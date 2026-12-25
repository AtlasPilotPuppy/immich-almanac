# Moments, events and trips

**In:** assets (after stacking), location, faces. **Out:** `moment`, `event`, `trip`, albums.

## Moments (per owner)

Walk assets by local time. Start a new moment when any holds:
- gap > 3 h;
- gap > 45 min and no shared recognised face;
- distance > 2 km and gap > 10 min;
- the local day changes and gap > 90 min.

Exclude from moments: screenshots, documents, and suspected scans of old photos.

## Missing location

Only part of a library carries GPS. For an asset without it, borrow from, in order: the same
owner's nearest shot within 30 min; another family member's shot within 30 min whose faces overlap.
Store in `inferred_location` with the source; never write it into EXIF.

## Home

Per owner and per calendar year: the ~5 km cell seen on the most distinct days. A change of cell
lasting more than 60 days is a move, not a trip. Allow the user to correct it.

## Trips

Consecutive moments more than 50 km from home, spanning at least one night. Bridge gaps without
location if the days on both sides are away. Adjacent away days merge into one trip. Compare with
`trip_detection.py` in immich-memories (research/prior-art.md) before implementing.

## Family events

Moments from different owners merge into an `event` when their times overlap or are within 30 min
and they share a place (< 1 km) or recognised people. An event becomes a shared album only if
family sharing is enabled (see security-privacy.md). Album owner: the contributor with most photos.

## Publishing

An album per trip, and per moment rated significant. Not one album per moment: that would bury the
user's own albums. Album titles come from place and date until a model supplies a better one.

**Accept:** moment boundaries agree with the gold set (boundary F1 >= 0.8); every trip on a
hand-written list for one user is found; no trip inside the home cell.
