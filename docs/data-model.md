# Data model (`almanac` schema)

Implemented in `contracts/migrations/0001_init`: `user_setting`, `job`, `run`, `change`,
`model_call`.

Each stage adds its tables in its own migration. No foreign keys into `public`.

| Table | Key | Holds | Stage |
|---|---|---|---|
| `asset_feature` | asset_id | owner_id, source checksum, PDQ hash and quality, blur, exposure, flags (screenshot, document, scan, sensitive), aesthetic score, model versions | quality |
| `hash_band` | (band, value, asset_id) | banded PDQ lookup | similarity |
| `group_stack` / `group_stack_asset` | id | owner_id, kind, primary, score, published Immich stack id | similarity |
| `moment` / `moment_asset` | id (stable hash of owner and first asset) | start, end, centroid, place, significance, title | moments |
| `event` / `event_moment` | id | family-wide grouping of moments from several owners | moments |
| `trip` / `trip_moment` | id | dates, places, distance from home | moments |
| `home_location` | (owner_id, from_date) | inferred home cell | moments |
| `inferred_location` | asset_id | lat, lon, source asset, confidence. EXIF is never changed | moments |
| `score` | (asset_id, kind) | value, producer, run_id | ratings |
| `decision` | (asset_id, prompt_version) | the `decision` schema output | cloud |
| `recap` | id | subject (trip, month, year, person), asset list, text, published album id | highlights |
| `date_proposal` | asset_id | proposed range, evidence, status, original value | history |

The embedding model and dimension differ between instances (Immich 4 defaults new installs to
a 768-dimension model), so read them at run time.

Derived rows record the asset checksum or model version they came from, so a changed input or
model marks them stale. A reconcile job deletes rows whose assets are gone.
