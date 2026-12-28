---
name: almanac-models
description: Change what is sent to AI models or what is made of the answers - prompts, voices, which model does which step, prices, scores, labels, captions, the judge, what counts as private, benchmarks. Use before any paid run and before touching models/, detect.py, compose.py, captions.py, judge.py, quality/ or contracts/prompts.
---
# Models

The steps, from many and cheap to few and dear: free work on the server (stacks, privacy check, sharpness) → a small model scores the best frame of each stack → a mid model labels contact sheets and
writes about occasions → the top model only for key pictures and albums of special trips → a decision model checks each text. `docs/pipeline/cloud-tiers.md`, `docs/costs.md`, `docs/decisions/0004`.

## Always
- Through `models.Gateway`, from the worker, with **the owners of everything in the call**. It checks consent, the cache, the budget and the form of the answer, and books the cost.
- Put what is the same first (`prompt`) and what differs last (`about`): providers charge less for a beginning they know.
- **A changed word in a prompt or schema is a new cache key**, so everything it touches would be paid again. Say so, with the price, before doing it.
- Send small pictures: sheets from Immich's own previews, never originals, never metadata.
- Never one paid call for each photo of a library. Stack first, score the best frame, label a sheet for each occasion.
- Models and prices are in the settings file, not in the code. Check current prices and limits in the provider's docs, never from memory.
- A model that refuses or fails has a stand-in (`route`); a refusal of one sheet must not stop a run.

## What makes texts good
- The facts, not the adjectives. A wrong occasion spoils a day: names people gave to albums, festivals, places, who was there and the weather go in as context (`context.py`, `region.py`, `linked.py`), each marked as measured, confirmed,
  likely or a hint.
- Name the ceremony. Write as a person who was there, in the voice chosen on the page. Never invent an event, a quote, a relationship or who somebody is.
- What a judge finds wrong is a flag for a person to see, not a wall.
- Quality (how good the photo is) and worth (what it means to them) are two layers. A blurred picture of a proposal goes in; a perfect one of a receipt does not.

## Is it better?
- Compare on the same sample, before and after: `python -m almanac benchmark RUN --against earlier.json` (free), or `eval/benchkit` for models. Keep the output in `local/`.
- The truth is what a person corrected (`source='person'`, `photo_mark`) and facts that can be checked. **Names given to albums by hand are not the truth.**
- Try a handful and read them before paying for all. Say how many, what it costs, and what was looked at.
- A paid run is started by a person on the page. Do not start one, and do not raise a budget.
