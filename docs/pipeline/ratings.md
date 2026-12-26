# Star ratings

| Stars | Meaning |
|---|---|
| 1 | obvious reject (also a candidate for archive) |
| 2 | ordinary |
| 3 | good |
| 4 | highlight of its moment |
| 5 | standout beyond the moment: yearly reviews, prints |

On the 0 to 10 scale of the [quality gate](quality-gate.md): 1 star is 0 to 2, 2 is 3 to 5, 3 is 6, 4 is 7, 5 is 8 and more.

- Written only where the user has no rating.
- Local stage gives provisional 1-3. Cloud tiers may raise or lower Almanac's own ratings, never a
  user's. To know which is which, compare with the ledger: if the current value differs from the
  last one Almanac wrote, a person changed it, so leave it alone.
- Caps per stack primary and per period keep 4 and 5 meaningful (starting point: 5 stars for at
  most 1% of a year).
- SQL writes set `lockedProperties` so metadata re-extraction keeps the value. They write no XMP
  sidecar; sidecars need the API backend or a later export.
