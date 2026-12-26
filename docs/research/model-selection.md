# Model selection

> **Family photos, first result (80 labelled moments).** Right activity group: 0.86 for both Luna Decisions and HY4
> Flash. Exact activity: Luna Decisions 0.78 in two steps and 0.75 in one; HY4 Flash 0.70 and 0.74. The intervals
> overlap, so two steps are not proven better; keep them because people browse by group. All dimensions in one request:
> GLM 5.3 Flash agrees most on activities (0.74), then HY4 Flash 0.70, HY4.1 Flash 0.68, Luna 0.66. 62 of the 80
> answers started from suggestions by GLM, Luna and HY4 Flash, which flatters those three; on the 18 made without
> suggestions they score 0.46-0.51. No "best 4" question was answered, so highlight picking is untested on family photos.

Checked 2026-12-25. **Measured on public photos. Family photos are still to be tested and decide.**
Decision: [0004](../decisions/0004-models-per-task.md).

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

## Measured: hosted models
All Fireworks serverless models that accept images (bar three dear, old or duplicate ones) and three
OpenAI families. Thinking off, or "low" where it cannot be turned off. 95% bootstrap intervals; USD
per 1,000 calls at standard prices.

**Event, one contact sheet per album (133 albums, 23 types)**

| Model | Correct | USD/1k | Median time |
|---|---|---|---|
| Qwen4 Max, thinking | 89% [83, 94] | 2.10 | 2.6 s |
| GPT-6 Luna Decisions | 88% [82, 93] | 0.11 | 0.3 s |
| Kimi K3.1 Pro | 88% [82, 93] | 3.69 | 1.8 s |
| HY4.1 Flash | 88% [82, 92] | 0.18 (price assumed) | 0.7 s |
| HY4 Flash | 87% [81, 92] | 0.08 | 0.8 s |
| MiniMax M4, GLM 5.4, Inkling 2 Small, GPT-6.1 Terra, GLM 5.3 Flash, GPT-6.2 Sol, Muse Spark, Inkling 2 Mini, GPT-6 Luna, MiniMax M3.1 Flash, DeepSeek V4.1 Flash | 85-87% | 0.15-2.76 | 0.7-1.6 s |
| CLIP, local | 73% [65, 80] | 0 | - |
| Rune, Drex and every other model given only CLIP's tags as text | 72-73%, Kimi not compared | 0.01-1.03 | 0.1-1 s |

- No image model is reliably better than another here; all beat CLIP. Eight albums were missed by all
  eight models checked, so some labels are probably wrong or ambiguous.
- Confidence is usable. Luna Decisions: 98% right when at least 90% sure (87 albums), 44% below 60%
  (16 albums). CLIP: 97-100% right when at least 60% sure (52 albums), 57% below.
- 128 px tiles halve the price; scores were 1 to 5 points lower. Keep 256 px.

**Best 4 of 16 for a highlight album (40 albums; 0 random, 1 perfect)**

| Method | 768 px request (photos are 500 px) | 250 px | USD/1k at 250 px |
|---|---|---|---|
| **local head + HY4 Flash** | 0.48 [0.37, 0.58] | **0.50 [0.40, 0.59]** | 0.014 |
| local head + GLM 5.3 Flash | 0.49 [0.37, 0.59] | 0.47 [0.39, 0.56] | 0.031 |
| HY4 Flash | 0.42 | 0.40 | 0.014 |
| GLM 5.3 Flash | 0.40 | 0.42 | 0.031 |
| local head | 0.39 | - | 0 |
| DeepSeek V4.1 Flash, HY4.1 Flash, MiniMax M3.1 Flash, GPT-6 Luna | 0.31-0.35 | 0.31-0.41 | 0.030-0.054 |
| GPT-6 Luna Decisions | 0.30 | 0.29 | 0.020 |

- At 250 px, adding HY4 Flash to the local head gains 0.10 [0.04, 0.17]; adding the head to HY4
  Flash gains 0.10 [0.04, 0.16]. The combinations were tried after seeing the single scores, so
  confirm them on family photos.
- The local head was trained on other albums of the same dataset, an advantage it will not have on a
  new library.
- Best-worst ranking of eight costs more and did not do better: HY4.1 Flash 0.46, GPT-6.1 Terra 0.46,
  MiniMax M4 0.45, Luna Decisions 0.44, Qwen4 Max 0.42, all within noise.
- Thinking did not help MiniMax M4 or Qwen4 Max measurably.

**Technical quality (300 photos, rank correlation):** local head 0.84, GLM 5.3 Flash 0.84, Luna
Decisions 0.83, HY4 Flash 0.82, HY4.1 Flash 0.79, MiniMax M3.1 Flash 0.76. Keep it local.

## Architecture

| Stage | Model | Size sent | State |
|---|---|---|---|
| Junk and technical quality | local head on CLIP vectors | nothing | proven on public photos |
| Event, confident | CLIP | nothing | proven for broad events, not for niche activities |
| Event, unsure or niche | GPT-6 Luna Decisions (gives confidence) or HY4 Flash | one sheet, 256 px tiles | proven for broad events |
| Keepers and star ratings | local head + HY4 Flash | 250 px thumbnail | promising, confirm on family photos |
| Titles | small vision model, HY4 Flash or GLM 5.3 Flash first | one sheet | untested |
| Storylines | large model, mostly text | a few thumbnails | untested |

**Not used.** Nexus Auto (`auto`) answers 403 with an ordinary Fireworks key and asks for a Nexus
subscription. Rune and Drex are text-only. Zoom, Jev and others need keys this project does not have.

**Activities.** Personal libraries hold niche ones (snow sports, hunting, paragliding, monuments).
The family test uses two layers, 18 groups and then about 140 activities, decided once per moment, and
compares that with one flat list. See [requirements](../requirements.md).

## Image size
Never send originals. Immich already keeps a 250 px thumbnail and a preview (1440 px by default).

| Question | Send | Measured by |
|---|---|---|
| What is this moment? | one contact sheet of thumbnails | 128 against 256 px tiles |
| Is this photo a keeper? | smallest size that does not lose accuracy | 250, 512, 768, 1080 px; on public photos 250 was as good as 500 |
| Which of these near-identical shots is best? | larger, as focus and eyes need detail | later, on stacks |

Technical quality is judged locally, so no upload has to be large enough to show noise.

## Bake-off
`eval/arms.toml` lists the models; `eval/README.md` says how to run it. A tier's model is the
cheapest whose interval overlaps the best one's, and which beats the "must beat" column.
Public and family results are reported separately, and the family results decide.
