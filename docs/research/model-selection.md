# Model selection

Checked 2026-12-25. **Local results are measured; the hosted choices are proposals until the
bake-off has run.**

## What published benchmarks say about decision models

None covers judgments on personal photos (quality, keep or drop, event). Use them to choose
candidates, not winners.

| Model | Images | USD/MTok in | [ImageJevBench](https://benchmarkheaven.com/image-jev-bench) "intelligence" | [Zoom's own image tests](https://www.zoom.com/en/ai-research/introducing-zoom-decisions-apis-accurate-speech-reliable-action/) |
|---|---|---|---|---|
| Zoom Decisions Pro | yes | 0.10 | not listed | 86.0 |
| Jev 1.14 | preview | 0.042 | 49.9 | 86.3 (version not stated) |
| OpenAI Decisions (GPT-6 Luna) | yes | 0.10 | 45.0 | 80.2 |
| Drex Max (Nace, not on Fireworks) | yes | 0.06 | 67.0 | - |
| H2O-Lightning-31B (open weights) | yes | self-host | 75.6 | - |
| Clef (open weights) | yes | 0.24 | 47.4 | - |
| Fireworks Rune, Drex | **no** | 0.042, 0.035 | - | - |

- Zoom Pro's headline 83.9% and its first place on Fireworks' index are **text** results. On images
  Zoom reports it level with Jev. Its retention and training terms, image limits and image token
  counts are not documented on the pages we read.
- ImageJevBench's operator also sells decision models, and the page read does not define
  "intelligence" or list its tasks.
- Price per token hardly matters here: at an assumed 1,400 tokens per photo, 100,000 photos cost $6 at
  $0.042 and $14 at $0.10. Choose on accuracy and data terms.

## Measured: free local baselines

Public photos, code in `eval/`. 95% bootstrap intervals.

| Judgment | Method | Result |
|---|---|---|
| Which of 23 events is this album? (133 albums) | Immich's CLIP model, zero-shot | **73%** [65, 80] |
| Technical quality (300 photos) | small head trained on CLIP vectors + sharpness | rank correlation **0.84** [0.80, 0.87]; finds the worst fifth with AUC 0.94 |
| | sharpness alone | 0.60 [0.53, 0.67] |
| | LAION aesthetic head | 0.29 [0.17, 0.39] |
| Best 4 of 16 for a highlight album (40 albums; 0 random, 1 perfect) | small head trained on CLIP vectors | **0.39** [0.28, 0.50] |
| | LAION aesthetic head | 0.07 [-0.06, 0.20] |
| | sharpness | 0.01 [-0.08, 0.11] |

Consequences:
1. Drop the LAION aesthetic head from the plan: it is no better than chance at picking highlights.
2. Train small heads on vectors Immich already stores. Cost per photo is one dot product.
3. A paid decision model on every stack must clearly beat these heads to earn its place.

Limits: the quality head was trained and tested on the same dataset, and personal libraries will
differ. The highlight head was trained on non-commercial data: it shows feasibility and must not
ship. Train the shipped one on the gold set or on users' own favourites and ratings.

## Proposed architecture

| Stage | Family | First candidates | Must beat |
|---|---|---|---|
| Junk and technical quality | learned head on CLIP vectors | ours | sharpness |
| Is this moment worth more work? | **text** decision model over tags, place, people, dates | Fireworks Rune, Drex | CLIP alone |
| What activity or event is it? | **image** decision on a contact sheet, with place and date as text | OpenAI Decisions, small vision models | CLIP; text decision model |
| Uncertain or valuable photos only | **image** decision model | OpenAI Decisions | learned head |
| Moment title and occasion | small vision model on a contact sheet | GLM 5.3 Flash, HY4 Flash, DeepSeek 4.1 Flash, GPT-6 Luna | CLIP (event accuracy) |
| Key-photo ranking | mid vision model, best-worst sets | MiniMax M4, Qwen4 Max, GPT-6.1 Terra | small vision model |
| Storylines | large model, mostly text | Kimi K3.1 Pro, GPT-6.2 Sol | human review |

Providers are OpenAI and Fireworks only, so Zoom, Jev and others above are context, not candidates.
Fireworks' embedding and reranker models are text-only and have no job here yet.

**Activities.** CLIP's 73% is on 23 broad event types. Personal libraries hold niche ones (snow
sports, hunting, paragliding, monuments), where CLIP labels are expected to be weak. So CLIP tags are
only a hint in the prompt, and an image model decides once per moment, not per photo. The bake-off
uses 40 activities including "none of these".

**Nexus.** [Fireworks Nexus Auto](https://docs.fireworks.ai/nexus/auto.md) (model id `auto`) picks a
model per request and works with a normal Fireworks key. Its docs do not say whether images are
accepted. A router also makes cost and results vary between runs, so it must win clearly to be used.

## Image size
Never send originals. Immich already keeps a 250 px thumbnail and a preview (1440 px by default).

| Question | Send | Measured by |
|---|---|---|
| What is this moment? | one contact sheet of thumbnails | 128 against 256 px tiles |
| Is this photo a keeper? | smallest size that does not lose accuracy | 250, 512, 768, 1080 px |
| Which of these near-identical shots is best? | larger, as focus and eyes need detail | later, on stacks |

Technical quality is judged locally, so no upload has to be large enough to show noise.

## Bake-off
`eval/arms.toml` lists the models; `eval/README.md` says how to run it. A tier's model is the
cheapest whose interval overlaps the best one's, and which beats the "must beat" column.
Public and family results are reported separately, and the family results decide.
