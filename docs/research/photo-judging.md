# What makes a photo good

Read on 2026-12-26 to design the 0 to 10 scale and the dimensions in `contracts/quality.toml`. How they are used: [quality gate](../pipeline/quality-gate.md).

## How judges do it

| Source | What it says | What we took |
|---|---|---|
| Photographic Society of America: [judges' instructions](https://cdn.ymaws.com/psaphotoworldwide.org/resource/resmgr/pdf/divisions/ppd/ic/psa_judges_instructions_2025.pdf), [interclub scoring guide](https://cdn.ymaws.com/psaphotoworldwide.org/resource/resmgr/pdf/divisions/interclub/2026-27/pid-ic-scoring-2026-27.pdf) | Points 1 to 9 from three judges, on technical quality, impact and composition. 2 and 3 are extremely weak; 4 and 5 have "several problems or a single serious flaw"; 6 is competent; 7 very good; 8 outstanding; 9 superior and memorable. Strengths may make up for weaknesses. Judges are warned of a bias against subjects. | The steps of the scale, with 0 for junk and 10 for prize level added at the ends |
| PPA's twelve elements, [as printed by an affiliate](https://mdppa.wildapricot.org/resources/Pictures/Website%20Page%20Images/Image%20Competition%20Page/12%20Elements%20of%20a%20Merit%20Image.pdf), and [scoring bands](https://ppm.wildapricot.org/resources/Documents/Annual%20Image%20Competition%20Rules%2010.16.23.pdf) | Impact, technical excellence, creativity, style, composition, presentation, colour balance, centre of interest, lighting, subject matter, technique, story telling. 80 of 100 is merit, 95 exceptional. | The dimensions. Presentation (mount, border) is left out |
| [PSSA, On judging and evaluation](https://pssa.co.za/wp-content/uploads/2023/05/ON-JUDGING-AND-EVALUATION-Hendrik-Ferreira.pdf) | Layers, from focus and exposure, through composition, to story and feeling. The higher layers weigh more. Rules such as thirds are guidelines, and faults are not to be subtracted one by one. | The parts craft, light, picture, meaning; no fault lowers a score by itself |
| Guides to culling | For people sharp eyes are the first gate; after that the better expression beats the technically better frame. | The weights for portrait, group and candid |

## What research with many raters found

- [AADB](https://vision.ics.uci.edu/papers/KongSLMF_ECCV_2016/KongSLMF_ECCV_2016.pdf) (Kong et al. 2016) asked about eleven attributes chosen with professionals: interesting content, object emphasis, good lighting, colour harmony,
  vivid colour, shallow depth of field, motion blur, rule of thirds, balancing elements, repetition, symmetry.
- [Soydaner and Wagemans](https://arxiv.org/abs/2311.14410): content goes most with the overall score in AADB; the rule of thirds hardly does. In [PARA](https://arxiv.org/abs/2203.16754) quality does.
- General vision models praise too much and miss faults ([Venus](https://arxiv.org/abs/2602.23980), [PhotoEye](https://arxiv.org/abs/2509.18582)). A model that is asked for scores needs the
  steps in words, comparisons, and a check against people.

## What this server can measure, compared with people

Rank correlation, 1 is the same order. KonIQ-10k (CC BY 4.0) is about technical quality, AADB about taste. AADB's photos are for research only: it was used to
find out what is possible, and **nothing learned from it is in this repository**.

| On photos not learned from | Pixels | Immich's CLIP vector | Both |
|---|---|---|---|
| technical quality (KonIQ, 300 photos) | 0.73 | 0.77 | **0.86** |
| overall taste (AADB, 1,000 photos) | 0.43 | 0.74 | 0.76 |
| clear subject | 0.31 | 0.71 | 0.71 |
| vivid colour | 0.62 | 0.68 | 0.71 |
| interesting content | 0.28 | 0.64 | 0.65 |
| light, colour harmony, depth of field | 0.25 to 0.35 | about 0.48 | about 0.50 |
| balance, rule of thirds, repetition | 0.07 to 0.14 | about 0.3 | about 0.3 |
| symmetry, motion blur | up to 0.10 | up to 0.18 | up to 0.20 |

- So the server scores the craft itself, on the open KonIQ data (`benchkit.technical`, `contracts/technical.json`): off by 0.65 of 10 points on average. That score hardly
  follows taste (0.40 on AADB).
- Taste can be learned from few thousand answers on vectors Immich already has. Ours have to come from the people who use it.
- Composition cannot be measured this way. It needs a person, or a vision model that sees the photo and is checked against people.
- A free test for a leaning horizon was tried. Of the 20 photos it called crooked most showed ropes, railings and roads. It only asks, and only for landscapes and photos from the air.
- MIT-licensed LAION aesthetic head: 0.25 on AADB, 0.29 on KonIQ. Not used.

## Print size
300 pixels per inch for a print in the hand, 150 for one on a wall seen from about a metre (sharp eyes resolve 3438 / distance in inches). 12 megapixels give 34 x 26 cm and 68 x 51 cm.
Hand-held, a photo is at risk when exposed longer than 1 / focal length (35 mm equivalent); stabilisation gains about a stop or more, so only twice as long is told.
