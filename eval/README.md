# Gold set (not built yet)

A local labelling tool over previews. Labels: which shots belong in one stack, the best of each
stack, junk, moment boundaries, favourites. Sample across years, users, cameras and phones, with
deliberate hard cases (bursts with movement, night, documents, scans).

Labels and image lists live in `eval/data/` (ignored by git) and never leave the server.
Split once into tuning and held-out parts; report results only on the held-out part.

# Model bake-off (built)

Public photos: [CUFED AlbumBench](https://huggingface.co/datasets/Shawn-Huang/CUFED-AlbumBench)
(CC BY-NC 2.0, evaluation only) and [KonIQ-10k](https://doi.org/10.18419/DARUS-2435) (CC BY 4.0).

Family photos: `benchkit.family` samples moments from a restored database copy, holds back likely
sensitive photos, and serves a local review page. Only moments approved there can be sent. Images,
labels and results stay in the ignored `eval/data/`; ids and paths stay in `local/`.

```sh
cd eval
python -m benchkit.data cufed; python -m benchkit.data koniq      # about 700 MB
BENCH_ML_URL=http://<ml>:3003 python -m benchkit.local embed      # testbed "eval" profile
BENCH_ML_URL=http://<ml>:3003 python -m benchkit.local score
BENCH_DSN=... python -m benchkit.family vectors                    # then pick, then review
python -m benchkit.run --arms luna-decisions,fw-glm-flash --tasks event,family_event --budget 12
python -m benchkit.report
```

| Task | Asks |
|---|---|
| `event`, `event_text` | which of 23 events; from a contact sheet, or only from local tags |
| `importance`, `importance_context` | highlight-worthiness of one photo; without and with the event named |
| `rank_sets` | best and worst of eight, combined into a ranking |
| `quality` | technical quality |
| `family_flat` | one list of every activity in `contracts/taxonomy/activities.toml` |
| `family_group`, `family_specific` | the two-layer version; the report combines them |
| `family_facets` | scene, subjects, light and importance in one request, scored by overlap (F1) |
| `family_suggest` | everything at once, to fill in the review page. Answers a person only corrected are marked `assisted` and favour the three models that made the guess, so compare models on the others |
| `family_importance*`, `family_rank_sets` | highlights, at several image sizes |

Results are cached per item, so a rerun costs nothing. Keys: `deploy/bench/compose.yml`, or the environment.
