# Print and frame picks

**In:** standout assets. **Out:** one album per use.

| Check | Print | Frame |
|---|---|---|
| Source | the original (the one place originals are read) | preview is enough |
| Resolution | >= 250 dpi at the target size | >= the display's pixels |
| Aspect | crop to 3:2, 4:3, 5:7 without cutting a face | match the frame's orientation |
| Sharpness | on the original at full size | preview |
| Content | no screenshots, documents or sensitive items | also nothing private for a shared room |

**Built (`almanac.choose`, numbers in `contracts/worth.toml` `[choose]`).** Each trip, part and big day proposes its own prints:

1. Whatever a person called "Print or frame".
2. Outstanding photos: quality 8 or more.
3. The best of this trip: one picture of family (or, without family, of people), one view, one other moment. Best means compared with the
   rest of the trip, by album score plus half its meaning points, so the best family picture counts although it is a 5. It needs quality 4
   (family) or 5, and enough pixels for 18 x 13 cm (`quality.facts.prints`). It says nothing yet about grain at that size.

They are proposals. A person changes them on the Trips page, and that choice holds for every later run.

Later, across all trips: filter locally, then best-worst ranking with the mid tier, then diversify across people,
places and years. Print picks are proposals a person approves. RAW-only assets need a rendered
JPEG and are skipped at first.
