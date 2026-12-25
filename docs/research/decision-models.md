# Decision models for the per-stack tier

Checked 2026-12-25 against live vendor pages and model cards. No API was called and no weights were run. Unconfirmed points are marked **unverified**.

A decision model takes a state plus typed questions and returns probabilities, not text. Almanac needs it to look at **one image per stack** and answer type, composition and notable-flag questions.

## Summary

| Option | Images | Price per 1M input | Maturity | Fit |
|---|---|---|---|---|
| OpenAI Decisions (`gpt-6-luna`) | yes | $0.10, output free | GA | hosted baseline |
| Jev 1.16 (TypeSafe) | **preview** | $0.042 ($0.021 to Dec 31) | text stable, images not production ready | cheap, but see data terms |
| Fireworks Rune | **no** | $0.042 | serverless since 2026-10-27 | text context only |
| Fireworks Drex | **no** | $0.035 | listed 2026-12-24 | text context only |
| Open weights (local) | yes, several | hardware only | weeks to months old | best for privacy |

Recommendation (our judgment): do not commit before the bake-off. Build one adapter around the common question types, and favour a local model if it gets close to the hosted baseline.

## 1. OpenAI Decisions API

Sources: [guide](https://developers.openai.com/api/docs/guides/decisions), [reference](https://developers.openai.com/api/reference/resources/decisions/methods/create).

`POST https://api.openai.com/v1/decisions`. Generally available. Only model: `gpt-6-luna`.

```json
{
  "model": "gpt-6-luna",
  "input": [{"role": "user", "content": [
    {"type": "input_text", "text": "Judge this family photo."},
    {"type": "input_image", "image_url": "data:image/jpeg;base64,<BASE64>", "detail": "low"}
  ]}],
  "questions": [
    {"type": "predicate", "name": "eyes_closed", "instructions": "Does a main subject have closed eyes?"},
    {"type": "choice", "name": "kind", "instructions": "What kind of photo is this?",
     "choices": [{"value": "portrait"}, {"value": "nature"}, {"value": "pet"}, {"value": "other"}]},
    {"type": "score", "name": "composition", "instructions": "How strong is the composition?",
     "levels": [{"label": "poor"}, {"label": "fair"}, {"label": "good"}, {"label": "excellent"}]}
  ]
}
```

```json
{
  "model": "gpt-6-luna",
  "answers": [
    {"type": "predicate", "name": "eyes_closed", "probability": 0.04},
    {"type": "choice", "name": "kind", "choice": "portrait", "confidence": 0.9,
     "probabilities": [{"value": "portrait", "probability": 0.93}]},
    {"type": "score", "name": "composition", "score": 1.8, "confidence": 0.5,
     "probabilities": [{"value": 2, "label": "good", "probability": 0.6}]}
  ],
  "usage": {"input_tokens": 900, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
            "output_tokens": 0, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 900}
}
```

(Values illustrative, arrays shortened.)

- **Question types:** `predicate`, `choice` (2 to 255 options; value is string or boolean), `score` (2 to 10 levels). 1 to 400 questions.
- **Refusals:** any single answer can be `{"type": "refusal", "name": ...}`. Handle it; photos of children or medical scenes might trigger it (**unverified**).
- **Images:** `data:` or public `http(s)` URLs, no `file_id`. `detail`: `low`, `high`, `auto` (default), `original`. Question instructions can carry their own images. General [vision limits](https://developers.openai.com/api/docs/guides/images-vision): PNG, JPEG, WEBP, non-animated GIF; 512 MB and 1,500 images per request.
- **Image tokens:** 32 px patches times a model multiplier ([vision guide](https://developers.openai.com/api/docs/guides/images-vision)). `gpt-6-luna` is not in the published sizing or multiplier tables, so its count is **unverified**. Read `usage`.
- **Price:** $0.10 per 1M uncached input, no output charge. Cached $0.01, cache write $0.125, 2x above 272K input tokens, +10% regional ([model page](https://developers.openai.com/api/docs/models/gpt-6-luna), [pricing](https://developers.openai.com/api/docs/pricing)). Whether Batch or Flex discounts apply to `/v1/decisions` is **unverified**.
- **Caching:** only the shared `input`, from 1,024 tokens. Questions are outside the cached prefix.
- **Rate limits:** the model page lists 5,000 RPM and 2M TPM on the lowest paid tier; whether Decisions shares them is **unverified**.
- **Retention:** not used for training; abuse-monitoring logs up to 30 days; Zero Data Retention only for eligible customers. Images flagged by the CSAM classifier are kept for review even under ZDR ([data controls](https://developers.openai.com/api/docs/guides/your-data)).
- [Azure](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/decisions) offers a separate `/openai/v1/decisions`.

## 2. Jev (TypeSafe AI)

Sources: [API](https://docs.typesafe.ai/api), [models](https://docs.typesafe.ai/models), [images](https://docs.typesafe.ai/images), [errors](https://docs.typesafe.ai/api/errors).

`POST https://api.typesafe.ai/v1/systemone`, bearer auth. US-only host `api.us.typesafe.ai` at 1.1x.

```bash
curl https://api.typesafe.ai/v1/systemone \
  -H "Authorization: Bearer $TYPESAFE_API_KEY" -H "Content-Type: application/json" \
  -H "TypeSafe-Danger-Zone-Images: true" \
  -d '{
    "model": "jev-1.16.0",
    "state": {"photo": "img-7f3a", "context": "indoor, evening"},
    "assets": {"img-7f3a": {"type": "image", "format": "jpg", "data_base64": "<BASE64>"}},
    "questions": {
      "eyes_closed": {"type": "noul", "instructions": "Does a main subject in `photo` have closed eyes?"},
      "kind": {"type": "choice", "instructions": "What kind of photo is `photo`?",
               "criteria": {"portrait": "people posing", "nature": "landscape", "other": "anything else"}},
      "composition": {"type": "score", "instructions": "How strong is the composition of `photo`?",
                      "criteria": ["poor", "fair", "good", "excellent"]}
    }
  }'
```

```json
{
  "model": "jev-1.16.0",
  "answers": {
    "eyes_closed": {"type": "noul", "noul": 0.03},
    "kind": {"type": "choice", "choice": "portrait", "probabilities": {"portrait": 0.95, "nature": 0.01, "other": 0.04}, "confidence": 0.9},
    "composition": {"type": "score", "score": 1.9, "probabilities": {"0": 0.05, "1": 0.2, "2": 0.55, "3": 0.2}, "confidence": 0.4}
  },
  "usage": {"input_tokens": 900, "output_tokens": 12}
}
```

(Illustrative.)

- **Question types:** `noul`, `choice` (up to 255 options, [docs](https://docs.typesafe.ai/primitives/choice)), `score` (up to 10 levels, [docs](https://docs.typesafe.ai/primitives/score)), `box` (locate in an image; Jev 1.14+). No fixed question count; bounded by context.
- **Context:** 64k per request, 32k per question; 262k with `TypeSafe-Danger-Zone-Long-Context: true`.
- **Images:** preview. TypeSafe says they are not ready for production and format and limits can change. PNG or JPEG; each side 280 to 1568 px; 16 MiB per file; 32 MiB per request. EXIF is stripped and **orientation is not applied**, so rotate pixels first. Each reference to an image is billed again. Token estimate per image is not published.
- **Versions:** pin `jev-1.16.0` (long-term support to at least 2028-12-16). `jev-latest` points to 1.14.0, `jev-preview` to 1.16.0.
- **Price:** $0.042 per 1M input, output free. 1.16 is $0.021 through 2026-12-31. Image tokens bill as input.
- **Errors:** 400, 401, 413, 422, 429, 529; back off and honor `retry-after`. Rate limits are per organisation, shown in the console.
- **Retention:** not trained on requests. ZDR is for enterprise accounts on request, does not cover caching, and allows keeping flagged content ([privacy policy](https://typesafe.ai/legal/privacy-policy), [DPA](https://typesafe.ai/legal/data-processing)). No fixed retention period otherwise.
- **Blocker to check:** DPA section 2.6 says the customer will not submit biometric data, precise geolocation, or data of children under 13 (among other categories) unless necessary for use of the service and permitted by law. A family library has all three. Get a view on this before sending real photos, and never send GPS.

## 3. Fireworks Rune (and Drex)

Sources: [Decisions](https://docs.fireworks.ai/api-reference/post-decisions), [System One](https://docs.fireworks.ai/api-reference/post-systemone), [pricing](https://docs.fireworks.ai/serverless/pricing), [Rune](https://fireworks.ai/models/fireworks/rune).

Two shapes on `https://api.fireworks.ai/inference/v1`:

- `POST /decisions`: OpenAI shape, so `questions` is an array with `predicate`, `choice`, `score`.
- `POST /systemone`: Jev shape, so `questions` is a map with `noul`, `choice`, `score`.

```json
{"model": "accounts/fireworks/models/rune",
 "input": "Moment: 14 photos over 2 hours. Tags: cake, candles, indoor.",
 "questions": [{"type": "predicate", "name": "celebration", "instructions": "Is this a celebration?"}]}
```

```json
{"model": "accounts/fireworks/models/rune",
 "answers": [{"type": "predicate", "name": "celebration", "probability": 0.98, "confidence": 0.96}],
 "usage": {"input_tokens": 212, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
           "output_tokens": 0, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 212}}
```

- **Images:** none. `input_image` or `images` returns 400.
- **Limits:** 256 questions; 208 options; 2 to 10 levels; 256K context; 16K tokens of question text; 4 MiB state; 8 MiB body; 5 minutes. `safety_identifier` is ignored; `reasoning_effort` must be `none` or omitted.
- **Price:** $0.042 input, $0.0084 cached, output $0. No Priority. Rune runs on US capacity.
- **Errors:** 400, 413, 422, 429 and 503 (with `Retry-After`), 502, 504.
- **Retention:** the general open-model [zero data retention](https://docs.fireworks.ai/guides/security_compliance/data_handling) policy; see [fireworks.md](fireworks.md).
- **Drex** ([page](https://fireworks.ai/models/fireworks/drex)): from Nace, $0.035 / $0.007 cached, 262k context, serverless, no image input, listed 2026-12-24. Not in Fireworks' docs yet, so API behaviour is **unverified**. Nace's own hosted [Drex Max](https://console.nace.ai/docs/drex/reference/models) is listed as taking images (**unverified**; not on Fireworks serverless).

Use: moment-level questions over text context (Immich tags, people count, time span, CV scores). Not for looking at the photo.

## 4. Open-weight models, local

The field is large and new; [awesome-decision-models](https://github.com/AnotiaWang/awesome-decision-models) indexes it. Publisher scores use different benchmarks and are not comparable. Candidates with image input:

| Model | Size / base | License | Images | Notes |
|---|---|---|---|---|
| [pplx-decider-flash-v1.3](https://huggingface.co/perplexity-ai/pplx-decider-flash-v1.3) | Qwen3.5-4B | Apache-2.0 | yes, resized to 1.6 MP | default 32,768 token limit |
| [pplx-decider-v1.3](https://huggingface.co/perplexity-ai/pplx-decider-v1.3) | Qwen3.8-27B | Apache-2.0 | yes | also [hosted](https://docs.perplexity.ai/docs/decisions/quickstart) |
| [Intern-Decision-4B](https://huggingface.co/internlm/Intern-Decision-4B) | Qwen3.5 | Apache-2.0, plus the Qwen license file | up to 8 | default 8,192 tokens; over-length is rejected |
| [d1-3B](https://huggingface.co/LiquidAI/d1-3B) | 3.1B | [LFM Open License](https://huggingface.co/LiquidAI/d1-3B/blob/main/LICENSE) (has a $10M revenue threshold) | yes | 32,768 context; publishes Jetson latency |
| [Clef / Clef-flash](https://huggingface.co/Cloudflare/clef) | Qwen3.8-27B (Clef) | Apache-2.0 | yes, and video | tested on an H200; SGLang serving |

Also listed there but cards not read (**unverified**): [Decision 2.0](https://huggingface.co/collections/vllm-sr/decision-20), [Strands Decider](https://github.com/strands-labs/strands-decider), and runtimes in [Ollama](https://ollama.com/blog/ollama-now-supports-jev-style-decision-models) and [llama.cpp](https://huggingface.co/blog/ggml-org/decision-models-in-llamacpp). Some strong-looking weights are non-commercial only (for example [OpenJev](https://huggingface.co/openjev/openjev), CC BY-NC 4.0).

Request shape (pplx-decider card): a dict with `state` (string, dict or list), optional `images` (paths, data URLs or PIL images) and Jev-style questions. Others above describe the same `noul` / `choice` / `score` idea, but exact Python signatures differ; check each card. Clef states full Jev `/v1/systemone` compatibility.

```python
# d1-3B, from its card (loading code omitted)
model.system_one(None, {"cats": cats}, images=[image])
```

- **Cost and retention:** no API fee; images stay on our hardware.
- **Speed:** pplx-decider encodes the state and images once per question, per its card, so latency grows with question count. Measure it.
- **VRAM and throughput on our hardware:** **unverified**.

## 5. Common adapter

```
Question  {id, kind: bool | choice | score, instructions, options[] | levels[]}
Answer    {id, p_true | {option: p} | expected_score, confidence | null, refused: bool}
Usage     {input_tokens, cached_tokens, latency_ms, model_version}
```

Traps: `predicate` vs `noul`; array vs map; `levels` objects vs `criteria` strings; OpenAI predicates have no `confidence`; `confidence` is not defined identically across vendors, so calibrate thresholds **per model** on our labels.

## 6. Bake-off

### Data

- 1,000 stack representatives from the 2022-onward set, sampled by year, camera or phone, indoor and outdoor, people and none, with screenshots, documents and blurred shots included. Add extra rare positives (major events), and report them separately.
- Two people label; disagreements are resolved. Split 200 for prompt tuning, 800 held out.
- Same 1568 px JPEG, rotated upright, EXIF and GPS stripped, for every arm.
- Keep images and labels out of the repository. Get the data-terms answer (section 2) before the hosted arms use real photos; otherwise use openly licensed images.

### Question set (identical wording for all arms)

| ID | Kind | Question |
|---|---|---|
| type | choice | portrait, group, nature, pet, food, attraction, document, screenshot, other |
| sharp | score (4) | focus on the main subject |
| exposure | score (4) | lighting and exposure |
| composition | score (4) | framing, subject placement, rule of thirds |
| eyes_closed | bool | a main subject has closed or half-closed eyes |
| junk | bool | accidental, utility or unwanted shot |
| celebration | bool | birthday, wedding, festival or similar |
| milestone | bool | possible major life event (birth, hospital, accident, graduation) |
| print_worthy | score (4) | would you frame this? |

### Arms

| Arm | Model |
|---|---|
| A | OpenAI Decisions `gpt-6-luna`, `detail` low and high |
| B | Jev `jev-1.16.0`, images preview |
| C | local `pplx-decider-flash-v1.3` |
| D | local `d1-3B` or `Intern-Decision-4B` |
| E | control: Fireworks `glm-5p3-flash` with `json_schema` (no calibrated probabilities) |
| F | floor: Rune and Drex on text context only, no image |

### Metrics

- Per question: accuracy and macro-F1; rank correlation for scores.
- Calibration: Brier score and expected calibration error.
- Selective use: the share auto-decided at 95% precision, and the resulting escalation rate. **This drives pipeline cost.**
- Recall on `milestone` and `celebration`; false-discard rate on `junk` (the costly error).
- Stability: repeat 100 images three times, and shuffle option order.
- Refusals, errors, p50 and p95 latency, images per second.
- Tokens from `usage` and cost per 1,000 images.

### Cost estimate

Assumes about 1,400 input tokens per image with questions (**unverified**, especially for image tokens) and 300 output tokens for arm E.

| Arm | Per 1,000 images | Per 100,000 |
|---|---|---|
| A | $0.14 | $14 |
| B | $0.06 ($0.03 to Dec 31) | $5.90 |
| C, D | $0 API | power and hardware |
| E | $0.36 | $36 |
| F (about 1,000 text tokens) | $0.04 | $4 |

A full bake-off, including a few tuning rounds and repeats, should stay under $5 in API fees at these assumptions.

### Decision rule

Pick the cheapest arm whose false-discard rate on `junk` is within an agreed limit (start at 1%) and whose milestone recall is within 5 points of the best. Prefer local on a tie.
