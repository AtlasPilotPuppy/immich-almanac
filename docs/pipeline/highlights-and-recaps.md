# Highlights and recaps

**In:** moments, trips, scores, people, places. **Out:** `recap`, albums, anniversary memories.

## Importance
Moment score from: photos and stacks relative to the owner's usual, number of named people and
photographers, distance from home, holiday or birthday, favourites and ratings, and the model's
significance. An asset is **standout** when it is strong within its moment and the moment is
strong within its period.

## Ranking finalists
Best-worst sets of up to 8 with a Bradley-Terry fit, and swap-order judging for the last pairs.
Port Winnow's `ranking.py` (MIT) with attribution. Add earlier winners as anchors so scores stay
comparable across runs.

## Selection
Quota by moment first, then by score, so one busy afternoon cannot fill a year. Diversify over
people, places and days. One photo per stack.

| Recap | Size (start) |
|---|---|
| Trip | 20-60 |
| Month | 20-40 |
| Year | 60-120 |
| With a person | 30-60 |

## Publishing
- An album per recap, its storyline in the description. Regeneration updates the same album and
  never removes a photo a person added.
- Memories support only `on_this_day` and `birthday` with no title: use them for trip
  anniversaries and birthdays, saved, so Immich does not expire them.
- Replay films: create the album, then `generate --from-album` in immich-memories.

## Storyline rules
Facts only from the context block. Names only from named people. No inference about health,
relationships or pregnancy from appearance.
