# Cloud tiers

All calls go through `models.Gateway` (consent, cache, budget, schema check). Model IDs and prices
are configuration: catalogues change weekly. Details: research/fireworks.md, decision-models.md.

| Tier | Unit | Asks | Model ([evidence](../decisions/0004-models-per-task.md)) |
|---|---|---|---|
| T1 decision | one stack primary | category, portrait, composition, keep, notable | local head + `hy4-flash` on the thumbnail |
| T2 moment | contact sheet of up to 12 tiles | title, occasion, significance, key tiles | event: GPT-6 Luna Decisions or `hy4-flash`; title: untested |
| T3 verify and rank | candidates of significant moments | confirm events and trips, best-worst ranking | no gain shown over small models; skip unless family photos show one |
| T4 story | text plus a few thumbnails | storyline per trip, month, year, person | untested |

The table is the plan. What runs today: scores by small models, labels and captions by a middle one, key pictures of special trips by a large one
([costs](../costs.md)). Who writes captions and album texts, and from what: [captions](captions.md).

## T1 needs a decision
Fireworks' serverless decision models do not accept images. Run the bake-off in
research/decision-models.md (OpenAI Decisions, local open-weight models, a Fireworks VLM with JSON
schema, text-only Rune as a floor). Jev's data terms restrict biometric, precise location and
children's data; do not send family photos to it without clearing that. Until the bake-off, the
`decision` schema in `contracts/schemas` is the interface.

## Rules
- Send previews or smaller, rotated upright, with EXIF and GPS stripped. Pass place names as text.
- The batch API is paused: run our own bounded-concurrency queue, ramping up, and use Flex where
  the model has a Flex ID. Spot needs a high spending tier.
- Instructions and schema first, per-item content last, to benefit from prompt caching.
- Do not use the Responses API (it stores by default). Turn on data retention controls and check
  the speculator-adaptation setting in the Fireworks console.
- Fireworks reported security incidents in 2026: use a dedicated key with a monthly spend limit.
- Escalate to a higher tier only when the lower one is unsure or the item matters.

## Order of work
Newest years first. After the first year, compare spend and quality with the projection before
continuing backwards.
