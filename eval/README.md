# Gold set (not built yet)

A local labelling tool over previews. Labels: which shots belong in one stack, the best of each
stack, junk, moment boundaries, favourites. Sample across years, users, cameras and phones, with
deliberate hard cases (bursts with movement, night, documents, scans).

Labels and image lists live in `eval/data/` (ignored by git) and never leave the server.
Split once into tuning and held-out parts; report results only on the held-out part.

# Model bake-off (built)

Public photos only: [CUFED AlbumBench](https://huggingface.co/datasets/Shawn-Huang/CUFED-AlbumBench)
(CC BY-NC 2.0, evaluation only) and [KonIQ-10k](https://doi.org/10.18419/DARUS-2435) (CC BY 4.0).
This harness bypasses the consent gateway, so never point it at a real library.

```sh
cd eval
python -m benchkit.data cufed; python -m benchkit.data koniq      # about 700 MB
BENCH_ML_URL=http://<ml>:3003 python -m benchkit.local embed      # testbed "eval" profile
BENCH_ML_URL=http://<ml>:3003 python -m benchkit.local score
python -m benchkit.run --arms luna-decisions,fw-glm-flash --tasks event,importance --budget 2
python -m benchkit.report
```

| Task | Asks |
|---|---|
| `event`, `event_text` | which of 23 events; from a contact sheet, or only from local tags |
| `importance`, `importance_context` | highlight-worthiness of one photo; without and with the event named |
| `rank_sets` | best and worst of eight, combined into a ranking |
| `quality` | technical quality |

Results are cached per item, so a rerun costs nothing. Keys: `deploy/bench/compose.yml`.
