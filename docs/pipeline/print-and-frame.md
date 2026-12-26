# Print and frame picks

**In:** standout assets. **Out:** one album per use.

| Check | Print | Frame |
|---|---|---|
| Source | the original (the one place originals are read) | preview is enough |
| Resolution | >= 250 dpi at the target size | >= the display's pixels |
| Aspect | crop to 3:2, 4:3, 5:7 without cutting a face | match the frame's orientation |
| Sharpness | on the original at full size | preview |
| Content | no screenshots, documents or sensitive items | also nothing private for a shared room |

Start from photos a person scored 8 or more or called "Print or frame", then the learned score ([quality gate](quality-gate.md)). `quality.facts.prints` gives the largest good print.

Order: filter locally, then best-worst ranking with the mid tier, then diversify across people,
places and years. Print picks are proposals a person approves. RAW-only assets need a rendered
JPEG and are skipped at first.
