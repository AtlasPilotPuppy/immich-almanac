# 0004: Small models by default, large ones must earn their place

**Status:** provisional (2026-12-25). Public photos, and a first test on 80 labelled family moments.

1. **Technical quality: local.** Our small head on CLIP vectors matches the best hosted model tested.
2. **What is this moment: three small image models in one request each** (GLM 5.3 Flash, GPT-6 Luna, HY4 Flash),
   and two must agree. On family moments the best single answers got the group right in 86% and the exact
   activity in 70-78%; most of that sample started from these models' own suggestions, so expect less on new
   photos. About $0.002 per moment. Cheaper routes with one or two models are offered beside it.
3. **A person's hobbies settle close calls.** One model's vote is enough for something they do often.
4. **CLIP tags are only a hint** in the request. CLIP was right on 97% or more of public albums when at least
   60% sure, but niche activities are where it fails.
5. **One request for every dimension.** Asking group and then activity was not proven better, and costs twice.
   The two layers stay, for browsing.
6. **Keepers: local head plus HY4 Flash on the 250 px thumbnail**, averaging the two rankings. Untested on family photos.
7. **No large model for these judgments.** None beat the small ones at 10 to 40 times the price.
8. **No text-only decision model for events.** Rune and Drex only repeat the tagger's first guess. Luna Decisions
   did well (78% in two steps) but speaks another API, so it stays in the bake-off for now.
   For checking finished captions and weighing occasions it is used (`judge`): see [captions](../pipeline/captions.md).
9. **Titles come from facts, not from a model.** Storylines are open: writing quality has not been tested.

Evidence: [model selection](../research/model-selection.md).
