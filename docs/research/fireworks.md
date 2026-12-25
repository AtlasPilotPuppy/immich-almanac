# Fireworks AI: what Almanac codes against

Checked 2026-12-25 against live vendor pages. No paid API was called, so response samples are illustrative and behaviour on the wire is **unverified** until the first smoke test. Prices are USD per 1M tokens, written `input / cached input / output`.

## Summary

- Fireworks is usable for the VLM, mid-model and storyline tiers. Several cheap serverless models take images.
- Fireworks' serverless **decision** models (Rune, Drex) are **text only**. An image decision tier cannot use them directly. See [decision-models.md](decision-models.md).
- The Batch API is **paused**. Use Flex, or our own queue on Standard.
- Spot needs spending Tier 3 (at least $500 spent or added), so a small-budget backfill cannot count on it.
- Fireworks reported two security incidents in August to October 2026. Keep the key in a secret manager and set a spend limit.

## 1. API basics

| Item | Value | Source |
|---|---|---|
| Base URL (OpenAI-compatible) | `https://api.fireworks.ai/inference/v1` | [chat reference](https://docs.fireworks.ai/api-reference/post-chatcompletions) |
| Auth | `Authorization: Bearer $FIREWORKS_API_KEY` | same |
| Chat | `POST /chat/completions` | same |
| Embeddings, rerank | `POST /embeddings`, `POST /rerank` | [embeddings guide](https://docs.fireworks.ai/guides/querying-embeddings-models) |
| Decisions | `POST /decisions`, `POST /systemone` | [decisions](https://docs.fireworks.ai/api-reference/post-decisions), [systemone](https://docs.fireworks.ai/api-reference/post-systemone) |
| US-only host | `us.api.fireworks.ai`, separate (higher) rates | [US-only](https://docs.fireworks.ai/serverless/us-only-serverless), [pricing](https://docs.fireworks.ai/serverless/pricing) |

Chat parameters we rely on ([reference](https://docs.fireworks.ai/api-reference/post-chatcompletions)):

- `response_format`: `json_schema`, `json_object`, `grammar` or `text`.
- `service_tier`: `auto`, `default` (the default), `flex`, `priority`, `spot`. See section 4 for how Flex is selected in practice.
- `max_tokens` (alias `max_completion_tokens`; do not send both).
- `context_length_exceeded_behavior`: defaults to `truncate`, which silently shrinks `max_tokens`. **Send `error`.**
- `reasoning_effort`: support differs per model. Which vision models accept `none` is **unverified**.
- `prompt_cache_key`, `user`, `prompt_cache_isolation_key`.

### Image input

```bash
curl https://api.fireworks.ai/inference/v1/chat/completions \
  -H "Authorization: Bearer $FIREWORKS_API_KEY" -H "Content-Type: application/json" \
  -d '{
    "model": "accounts/fireworks/models/glm-5p3-flash",
    "messages": [{"role": "user", "content": [
      {"type": "text", "text": "Describe this contact sheet."},
      {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,<BASE64>"}}
    ]}]
  }'
```

Limits ([vision guide](https://docs.fireworks.ai/guides/querying-vision-language-models)):

- At most 120 images per request.
- Base64 images must total under 10 MB per request.
- URL images must be under 5 MB each and download within 1.5 s.
- Formats: png, jpg, jpeg, gif, bmp, tiff, ppm. HEIC and RAW are not listed, so convert first. Sending Immich preview JPEGs as base64 fits.
- No maximum resolution and no `detail` parameter are documented.

### Structured output

```json
{
  "model": "accounts/fireworks/models/glm-5p3-flash",
  "messages": [{"role": "user", "content": "Label this moment. Reply in JSON."}],
  "response_format": {"type": "json_schema", "json_schema": {"name": "moment", "schema": {
    "type": "object",
    "properties": {"title": {"type": "string", "maxLength": 80}, "notable": {"type": "boolean"}},
    "required": ["title", "notable"]
  }}},
  "max_tokens": 300,
  "context_length_exceeded_behavior": "error"
}
```

From the [structured output guide](https://docs.fireworks.ai/structured-responses/structured-response-formatting):

- Also tell the model in the prompt to produce JSON and include the schema; otherwise it may emit whitespace until the token limit.
- `finish_reason: "length"` means the JSON may be invalid.
- Most of JSON Schema 2020-12 works. External `$ref` does not. `pattern` is best effort.
- Using `json_schema` **disables reasoning output**.

### Usage fields

From the [chat reference](https://docs.fireworks.ai/api-reference/post-chatcompletions). Store these for every call; `usage` is the [billing source of truth](https://docs.fireworks.ai/serverless/overview).

```json
"usage": {
  "prompt_tokens": 2000, "completion_tokens": 300, "total_tokens": 2300,
  "prompt_tokens_details": {"cached_tokens": 512},
  "completion_tokens_details": {"reasoning_tokens": 0}
}
```

Non-streaming responses also carry performance headers such as `fireworks-prompt-tokens` and `fireworks-server-time-to-first-token`; `perf_metrics_in_response: true` puts metrics in the body.

## 2. Errors and retries

Source: [error codes](https://docs.fireworks.ai/guides/inference-error-codes), [rate limits](https://docs.fireworks.ai/serverless/rate-limits).

| Status | Meaning | Client action |
|---|---|---|
| 400, 404, 405, 422 | Bad request, model or path | Do not retry; park the item |
| 401, 403 | Bad key or no access (403 on Spot: not eligible) | Stop the run; on Spot, use Standard |
| 402, 412 | Billing or account state | Stop the run |
| 408, 504 | Timeout | Retry; consider a smaller prompt |
| 413 | Payload too large | Downscale or split |
| 429 | Rate limited | Wait `Retry-After`; else exponential backoff with jitter |
| 500 | Server error; docs say retrying alone is unlikely to help | Limited retry, then park |
| 502, 520 | Transient | Retry |
| 503 | Load shedding, possible even under your limit | Back off; honor `Retry-After` if present |

The exact error body schema is **unverified**. Fireworks never falls back from Spot to Standard for you.

```python
def delay(resp, attempt):
    ra = resp.headers.get("retry-after")
    return float(ra) if ra else min(60, 2 ** attempt) * (0.5 + random.random() / 2)
```

## 3. Serverless models

Method: all 38 pages of the [model library](https://fireworks.ai/models) (379 models) were crawled and each model page checked for "Serverless: Supported" and "image input". 26 are serverless, 18 of them with image input. Priority prices are from the [pricing page](https://docs.fireworks.ai/serverless/pricing). All IDs are `accounts/fireworks/models/<slug>`.

### With image input

| Slug (model page) | Standard | Priority | Context |
|---|---|---|---|
| [`hy4-flash`](https://fireworks.ai/models/fireworks/hy4-flash) | $0.07 / 0.003 / 0.281 | $0.0875 / 0.00375 / 0.35125 | 524k |
| [`hy4p1-flash`](https://fireworks.ai/models/fireworks/hy4p1-flash) ¹ | $0.07 / 0.003 / 0.281 | unverified | 524k |
| [`deepseek-v4p1-flash-1214`](https://fireworks.ai/models/deepseek-ai/deepseek-v4p1-flash-1214) | $0.15 / 0.003 / 0.60 | $0.1875 / 0.00375 / 0.75 | 1040k |
| [`glm-5p3-flash`](https://fireworks.ai/models/fireworks/glm-5p3-flash) | $0.15 / 0.03 / 0.50 | $0.1875 / 0.0375 / 0.625 | 1040k |
| [`ultramarine-1-flash`](https://fireworks.ai/models/fireworks/ultramarine-1-flash) | $0.15 / 0.03 / 0.50 | $0.1875 / 0.0375 / 0.625 | 1040k |
| [`inkling-2-mini`](https://fireworks.ai/models/fireworks/inkling-2-mini) | $0.15 / 0.015 / 0.50 | $0.1875 / 0.01875 / 0.625 | 1040k |
| [`minimax-m3p1-flash`](https://fireworks.ai/models/fireworks/minimax-m3p1-flash) | $0.15 / 0.015 / 0.60 | $0.225 / 0.0225 / 0.90 | 1040k |
| [`deepseek-v4p1-flash`](https://fireworks.ai/models/deepseek-ai/deepseek-v4p1-flash) | $0.30 / 0.006 / 1.20 | $0.375 / 0.0075 / 1.50 | 1040k |
| [`deepseek-v4p1-flash-1017`](https://fireworks.ai/models/deepseek-ai/deepseek-v4p1-flash-1017) | $0.30 / 0.006 / 1.20 | $0.375 / 0.0075 / 1.50 | 1040k |
| [`inkling-2-small`](https://fireworks.ai/models/fireworks/inkling-2-small) | $0.30 / 0.03 / 1.00 | $0.375 / 0.0375 / 1.25 | 1040k |
| [`minimax-m4`](https://fireworks.ai/models/fireworks/minimax-m4) | $0.80 / 0.05 / 3.10 | $1.20 / 0.075 / 4.65 | 1040k |
| [`muse-spark-open`](https://fireworks.ai/models/fireworks/muse-spark-open) | $1.25 / 0.15 / 4.25 | $1.875 / 0.225 / 6.375 | 1040k |
| [`glm-5p4`](https://fireworks.ai/models/fireworks/glm-5p4) ² | $1.40 / 0.26 / 4.40 | unverified | 1040k |
| [`qwen4-max`](https://fireworks.ai/models/fireworks/qwen4-max) | $1.50 / 0.075 / 4.50 | $1.875 / 0.09375 / 5.625 | 1040k |
| [`kimi-k3p1-pro`](https://fireworks.ai/models/fireworks/kimi-k3p1-pro) | $2.00 / 0.20 / 10.00 | $3.00 / 0.30 / 15.00 | 1040k |
| [`qwen3p8-max`](https://fireworks.ai/models/fireworks/qwen3p8-max) | $2.00 / 0.25 / 6.00 | $3.00 / 0.375 / 9.00 | not shown |
| [`ember-1`](https://fireworks.ai/models/fireworks/ember-1) | $3.00 / 0.30 / 15.00 | $3.75 / 0.375 / 18.75 | 1040k |
| [`kimi-k3`](https://fireworks.ai/models/fireworks/kimi-k3) | $3.00 / 0.30 / 15.00 | $3.75 / 0.375 / 18.75 | 1040k |

¹ On the library only; the pricing table lists "HY4 Flash". The page describes an import of a `-testing` checkpoint, so do not depend on it.
² On the library only; not yet in the pricing table.

### Without image input

| Slug | Standard | Note |
|---|---|---|
| [`rune`](https://fireworks.ai/models/fireworks/rune) | $0.042 / 0.0084 / 0 | decision model |
| [`drex`](https://fireworks.ai/models/fireworks/drex) | $0.035 / 0.007 / 0 | decision model, created 2026-12-24, not yet in docs |
| [`nemotron-lightning-3p5-30b-a3b`](https://fireworks.ai/models/fireworks/nemotron-lightning-3p5-30b-a3b) | $0.05 / 0.01 / 0.20 | |
| [`minimax-m3`](https://fireworks.ai/models/fireworks/minimax-m3) | $0.30 / 0.06 / 1.20 | |
| [`nemotron-3-ultra-nvfp4`](https://fireworks.ai/models/fireworks/nemotron-3-ultra-nvfp4) | $0.60 / 0.12 / 2.40 | |
| [`glm-5p3`](https://fireworks.ai/models/fireworks/glm-5p3) | $1.40 / 0.26 / 4.40 | |
| [`qwen3-embedding-8b`](https://fireworks.ai/models/fireworks/qwen3-embedding-8b) | $0.10 input | embeddings |
| [`qwen3-reranker-8b`](https://fireworks.ai/models/fireworks/qwen3-reranker-8b) | $0.20 input | reranker |

The catalogue changes weekly ([changelog](https://docs.fireworks.ai/updates/changelog)). Keep model IDs and prices in configuration.

### Suggested starting picks (our judgment, quality untested)

| Tier | First candidate | Fallback |
|---|---|---|
| Moment labelling (contact sheet) | `glm-5p3-flash` (Flex available) | `deepseek-v4p1-flash-1214` |
| Mid model on candidates | `minimax-m4` | `qwen4-max` |
| Storylines | `kimi-k3p1-pro` | `kimi-k3` |

## 4. Service tiers

Sources: [serverless modes](https://docs.fireworks.ai/serverless/serverless-modes), [pricing](https://docs.fireworks.ai/serverless/pricing), [Spot](https://docs.fireworks.ai/guides/spot-serverless).

| Tier | How to select | Price | Notes |
|---|---|---|---|
| Standard | nothing | base | |
| Priority | `"service_tier": "priority"` | about 1.25x to 1.5x | less load shedding; not on all models |
| Flex | **a different model ID** (`accounts/fireworks/routers/…-flex`) | 50% (DeepSeek 1214 Flex has its own rates) | slower, not preempted |
| Spot | `"service_tier": "spot"`, or a `-spot` model ID | 50% | Tier 3+ only; best effort; throughput can be zero |
| Fast, Ultra-fast | router model IDs | premium | not needed for backfill |

Flex exists for four models: `deepseek-v4p1-flash-1017-flex`, `deepseek-v4p1-flash-1214-flex`, `glm-5p3-flex`, `glm-5p3-flash-flex`. Image-capable ones: GLM 5.3 Flash Flex at $0.075 / 0.015 / 0.25 and DeepSeek 1214 Flex at $0.075 / 0 / 0.60. Flex eligibility by spending tier is not documented (**unverified**). The API's `service_tier` enum includes `flex`, but the guides select it only by model ID; use the model ID.

```json
{"model": "accounts/fireworks/routers/glm-5p3-flash-flex", "messages": []}
{"model": "accounts/fireworks/models/glm-5p3-flash", "service_tier": "spot", "messages": []}
```

## 5. Image token accounting

Fireworks documents image token counts only for [Qwen2.5 VL](https://docs.fireworks.ai/faq-new/billing-pricing/how-many-tokens-per-image), which is **not** in the serverless list above:

| Resolution | Tokens |
|---|---|
| 336×336 | 144 |
| 672×672 | 576 |
| 1024×1024 | 1,369 |
| 1280×720 | 1,196 |
| 1920×1080 | 2,769 |

How the serverless vision models count image tokens is **unverified**. Before budgeting, send one contact sheet at 3 or 4 sizes to each candidate and record `usage.prompt_tokens`.

Illustration only (assumes 2,000 input and 400 output tokens per moment on `glm-5p3-flash`): $0.0005 per moment, or $5 per 10,000 moments.

## 6. Rate limits and quotas

[Serverless rate limits](https://docs.fireworks.ai/serverless/rate-limits) are adaptive, per model, in tokens per minute. Ceilings by model size (total prompt / uncached prompt / generated): under 800B parameters 216M / 54M / 2.16M; 800B to 1.6T 129.6M / 32.4M / 1.296M; 1.6T and up 64.8M / 16.2M / 648k. These are ceilings; ceilings below Tier 3 are lower and unpublished.

- The limit rises 25% (at most every 15 minutes) when use exceeds half of it, so **ramp up** a backfill instead of bursting. It resets after 72 idle hours.
- Headers, not always present: `X-Ratelimit-Limit-Tokens-Prompt`, `-Uncached-Prompt`, `-Generated`, `-Cache-Adjusted-Prompt`.
- [Account quotas](https://docs.fireworks.ai/guides/quotas_usage/account-quotas): 6,000 requests per minute account-wide (10 without a payment method or credits). Billing is prepaid. A monthly spend limit pauses **all** requests when reached:

```bash
firectl quota update monthly-spend-usd --value <AMOUNT>
```

## 7. Batch

**Paused.** New jobs are not accepted and dataset uploads fail ([batch guide](https://docs.fireworks.ai/guides/batch-inference), [migration](https://docs.fireworks.ai/guides/batch-migration)); dataset APIs were retired on 2026-11-15 ([changelog](https://docs.fireworks.ai/updates/changelog)). The batch page still shows its old 50% price; ignore it. Alternatives ([large workloads](https://docs.fireworks.ai/guides/large-workloads)): Flex, Spot, or a preemptible dedicated deployment (50% off GPU time, can be killed without notice).

So Almanac needs its own resumable queue: bounded concurrency, retries, and results saved per item. Minimal "batch":

```python
with ThreadPoolExecutor(max_workers=8) as pool:
    for item, result in zip(todo, pool.map(call_with_retry, todo)):
        save(item.id, result)
```

## 8. Prompt caching

[Guide](https://docs.fireworks.ai/guides/prompt-caching):

- On by default. Reuses the longest exact prefix, so put instructions and schema first, images and per-moment context last.
- Serverless caches are separate per account. Entries last minutes to hours.
- Default cached discount is 50%; many models discount more (see section 3).
- Routing affinity: `prompt_cache_key` (preferred), `user`, or header `x-session-affinity`.
- Extra isolation: `prompt_cache_isolation_key` or header `x-prompt-cache-isolation-key`.

```json
{"model": "accounts/fireworks/models/glm-5p3-flash", "prompt_cache_key": "moment-labeller-v1", "messages": []}
```

Read hits from `usage.prompt_tokens_details.cached_tokens`.

## 9. Data retention and security

### Retention

- Open models: prompts and outputs are not logged or stored unless you opt in; metadata such as token counts is kept ([ZDR](https://docs.fireworks.ai/guides/security_compliance/data_handling)).
- Exceptions: the Batch API, and the **Responses API, which stores by default** (`store=true`) for up to 30 days. Use chat completions.
- The prompt cache is the one stated leftover, deleted within 24 hours. Fireworks may keep data where law or abuse prevention requires. It does not train general-purpose foundation models on inference content, but says it adapts a "speculator" (speculative-decoding drafter) on traffic "under a setting you control" ([data retention controls](https://docs.fireworks.ai/accounts/data-retention)). Where that setting lives is **unverified**; check the console before sending family photos.
- Admins can turn on Data Retention Controls, which reject requests that would persist content ([same page](https://docs.fireworks.ai/accounts/data-retention)):

```bash
firectl policy data-retention set --default on
```

- Certifications claimed: SOC 2 Type II, ISO 27001, 27701, 42001, HIPAA ([data security](https://docs.fireworks.ai/guides/security_compliance/data_security)).

### Security bulletins

From [fireworks.ai/security-bulletins](https://fireworks.ai/security-bulletins):

- **Incident 1 (August 3 to October 7, 2026):** unauthorized access using stolen credentials and a service vulnerability; for a small number of customers, secrets, model files and datasets were accessed. Stated as contained.
- **Incident 2 (October 23 to 30, 2026):** access through development machines at a third-party cloud provider; account and billing information of all accounts created before October 30 accessed, plus datasets, models or secrets for a small number. Stated as contained.
- Dataset upload and download for Batch and training were disabled as a result.

For Almanac: keep the key in a secret manager, never in Fireworks-side secrets, rotate it, set a spend limit, watch usage, and send downscaled previews with EXIF and GPS stripped.

## 10. Embeddings

[Guide](https://docs.fireworks.ai/guides/querying-embeddings-models). Serverless: `fireworks/qwen3-embedding-8b` (text, $0.10, resizable) and `qwen3-reranker-8b` ($0.20). Multimodal (Voyage Multimodal 3.5) needs a **dedicated deployment**. Use Immich's local CLIP vectors for image similarity; use Fireworks only for text, if at all.

```bash
curl https://api.fireworks.ai/inference/v1/embeddings \
  -H "Authorization: Bearer $FIREWORKS_API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "fireworks/qwen3-embedding-8b", "input": "beach day, sunset"}'
```

## 11. Decision endpoint (text only)

```bash
curl https://api.fireworks.ai/inference/v1/decisions \
  -H "Authorization: Bearer $FIREWORKS_API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "accounts/fireworks/models/rune",
       "input": "14 photos, 2 hours, tags: cake, candles, indoor.",
       "questions": [{"type": "predicate", "name": "celebration", "instructions": "Is this a celebration?"}]}'
```

Schema and limits: [decision-models.md](decision-models.md).

## 12. To verify with a key

1. Image tokens per size, per candidate model.
2. `json_schema` plus image input works on each candidate, and on its Flex ID.
3. Flex availability on our spending tier, and its latency.
4. `reasoning_effort: "none"` per model.
5. Error body shape and which rate-limit headers appear.
6. The speculator-adaptation setting.
7. Whether `drex` accepts `/decisions` as Rune does.
