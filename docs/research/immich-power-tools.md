# Can Almanac leverage immich-power-tools?

Researched 2026-12-25 against [immich-power-tools](https://github.com/immich-power-tools/immich-power-tools) `main` at commit `718bdef` (the v0.26.0 release merge). Findings come from reading the source. Nothing was built or run from it, so runtime behaviour is **not verified**. Paths below are relative to that repository.

## Answer

Use it as a **companion app users may also run**, not as a dependency. Link to a few of its pages, learn from a few of its ideas, and do our own reads and writes against Immich.

- It is a Next.js web UI for a signed-in person. Its HTTP routes are internal to that UI, not a documented or versioned API.
- It does no stacking, computes no ratings, and has no persisted index of moments, trips, people or places.
- Its latest release predates a needed Immich v4 fix (see [Immich v4](#immich-v4-compatibility)).

## Licence

`LICENSE` is GNU AGPL version 3 (verified). `package.json` has no `license` field. Almanac is MIT, so **no code, SQL, schema definitions or UI text may be copied or translated from it**. The descriptions here are of behaviour and ideas, in our own words. Implement from Immich's own API and schema, and do not keep its source open while writing the equivalent feature.

Calling a separately deployed instance over HTTP, or linking to it, does not by itself make Almanac a derivative work. This is an engineering reading, not legal advice.

## How it is built

- Next.js API routes under `src/pages/api/`, TypeScript.
- **Reads** go mostly straight to Immich's Postgres through Drizzle (`src/config/db.ts`, table mappings in `src/schema/`).
- **Writes** to Immich go through the Immich REST API, often via a pass-through proxy (`src/pages/api/immich-proxy/[...path].ts`). No direct insert, update or delete against the Immich database was found.
- Its own state (workflows, settings, API keys, import jobs) lives in a separate SQLite file (`src/db/`).
- Scheduled workflows and import jobs start with the server (`src/instrumentation.ts`).

## Auth model and who it serves

Source: `src/handlers/serverUtils/user.utils.ts`, `src/helpers/user.helper.ts`, `src/pages/api/users/login.ts`, `src/pages/api/auth/oauth/`.

1. **Per-user session.** A user signs in with Immich email and password (or OAuth). The Immich access token is stored in the `power-tools-session` cookie.
2. **Fallback.** With no session cookie, requests run as the owner of the configured `IMMICH_API_KEY`.

So it can serve every user, but **one at a time**: each signs in and sees their own data. Queries are mostly filtered by the current user's ID. There is no job that processes all users with one credential. Scheduled workflows run per workflow owner (`src/lib/workflow/scheduler.ts`); outside a browser session they need that owner's stored API key or the global one.

**Deployment caution.** Because of the fallback, anyone who can reach an instance with a valid key configured can act as the key's owner without signing in. Authorization is also not uniform across routes, and some analytics cover all users. Treat it as a trusted-network tool; do not expose it publicly on our behalf, and do not rely on it to enforce user isolation.

## Features and how they work

| Feature | How it works | Files |
|---|---|---|
| People list, rename, hide, birth date | Reads `person`, `asset_face`, `asset`; updates via `PUT /people/{id}` | `src/pages/api/people/list.ts`, `src/handlers/api/people.handler.ts` |
| Merge suggestions | Takes one face of the chosen person, ranks other people by cosine similarity on `face_search` embeddings (default threshold 0.5, at most 12 results); merges via `POST /people/{id}/merge` | `src/pages/api/people/[id]/similar-faces.ts` |
| Person page | Albums containing the person and cities/countries they appear in, from `album_asset`, `asset_face`, `asset_exif` | `src/pages/api/people/[id]/info.ts` |
| Potential albums, by day | Timeline assets in no album, grouped by capture date | `src/helpers/potentialAlbumsGrouping.helper.ts`, `potentialAlbumsAssets.helper.ts` |
| Potential albums, trips | See below | `src/helpers/trips.helper.ts` |
| Album tools | List with counts, merge, bulk delete, bulk share; writes use `/albums` and `/shared-links` | `src/pages/api/albums/` |
| Missing locations | Assets with no latitude, grouped by date or album; user picks a place (Immich place search) and it is saved with `PUT /assets` | `src/pages/api/assets/missing-location-*.ts`, `src/pages/assets/missing-locations.tsx` |
| Bulk date offset | Shifts capture time of selected assets with `PUT /assets` | `src/components/assets/assets-options/AssetOffsetDialog.tsx` |
| Analytics | EXIF distributions, storage per user, capture heatmap, geo and people counts, all SQL aggregates | `src/pages/api/analytics/` |
| Geo heatmap | GPS points, optionally filtered by album or person; map rendering may use Google Maps | `src/pages/api/assets/geo-heatmap.ts` |
| Rewind (year recap) | On request: photo count, countries, city count, top 4 albums, top 2 people, 4 favourites for a year; rendered as a video with Remotion | `src/pages/api/rewind/stats.ts`, `remotion/` |
| Find | An OpenAI-compatible model turns the typed sentence into a filter, then Immich `/search/smart`, `/search/metadata`, `/search/random` or `/search/statistics` run it. Per the code and README, library data is not sent to the model | `src/helpers/ai.helper.ts`, `find.helper.ts` |
| Workflows | Graph of trigger (new, updated or all assets), if/switch conditions (place, camera, date, rating, person, tag, face count and others) and actions (album add/remove/create, favourite, archive, tag); manual, cron or webhook; SQL to select, API to act | `src/lib/workflow/`, `src/pages/api/workflows/` |
| Cleanup finders | Assets lacking album, people, location or favourite; very short videos; a UI over Immich `GET /duplicates` | `src/pages/api/assets/orphan-finder.ts`, `empty-videos.ts`, `src/pages/assets/bulk-duplicate-finder.tsx` |
| Share links, shared imports | Its own signed filter links; import from Immich, Nextcloud or Ente shares | `src/pages/api/share-link/`, `import-shared/` |

Note that some delete actions default to permanent deletion rather than trash (`src/handlers/api/asset.handler.ts`).

### Trip detection (the closest overlap)

The idea, restated:

- Summarise each day that has unalbummed photos: count, average GPS position, most common city and country.
- Call "home" the city holding the most photos, positioned by the weighted average of those days.
- A day is "away" if it is more than 50 km from home, or, lacking GPS, names a different city. Days with no location count as home.
- A trip is a run of away days that tolerates gaps of up to 2 calendar days and needs at least 2 away days. It is named from start date and main city.

It is computed on request and not stored. Limits that matter to us: it sees only assets in no album, uses one all-time home (wrong after a move), averages the positions within a day (poor on travel days), groups on calendar dates, and works per owner, so a family trip is not joined across users.

### Stacking and ratings

No stacking: a `stackId` column is mapped but no feature uses it. Ratings are only read, as a search filter and workflow condition.

## What another service can call

- **Webhook:** `POST /api/webhooks/{token}` runs a workflow that a user has already defined (`src/pages/api/webhooks/[token].ts`). This is the only route designed for machine callers found. It takes the token, not a list of assets.
- **Health:** `GET /api/health`.
- **Everything else** expects the session cookie (or the key fallback). Do not build on these routes.
- **Deep links** read from the query string (verified in source, not by opening them):
  - `/people/{personId}`
  - `/albums/{albumId}?faceId={personId}`
  - `/albums/potential-albums?startDate=YYYY-MM-DD&endDate=YYYY-MM-DD`
  - `/assets/missing-locations?startDate=YYYY-MM-DD` or `?albumId={albumId}`

  These are UI internals and may change without notice. Make the base URL an optional setting and hide the links when it is unset.

A link-free integration also works: if Almanac writes standard Immich tags and ratings, users can build workflows on them.

## Immich v4 compatibility

- README: v0.22.0 and later require Immich 3.0 or newer; [v0.22.0](https://github.com/immich-power-tools/immich-power-tools/releases/tag/v0.22.0) dropped v2. v4 is not mentioned.
- Immich 3.2 renamed face-to-person columns and broke People and Albums ([#334](https://github.com/immich-power-tools/immich-power-tools/issues/334), [#335](https://github.com/immich-power-tools/immich-power-tools/issues/335), both closed). Direct database reads are exposed to this kind of break.
- [PR #365](https://github.com/immich-power-tools/immich-power-tools/pull/365), "Fix people list/counts on Immich v4", was merged into the `prerelease` branch on 2026-12-25. It is **not in v0.26.0**. Its author reports that v4 lets one person span several users' assets, and that the released People list drops people and undercounts.
- [PR #367](https://github.com/immich-power-tools/immich-power-tools/pull/367) (unnamed-face review) was open on the same date.
- Other features on v4: **not verified**.
- Design consequence for us: per the PR #365 description, do not assume a face's person belongs to the asset's owner. Verify this against Immich v4 itself before designing the people index.

## Recommendation per feature

| Feature | Verdict | Reason |
|---|---|---|
| Stacking | **Ignore** | Not provided; ours to build on Immich's stack API |
| Ratings | **Ignore** | Not computed; write them through Immich |
| Trips and potential albums | **Learn**, optionally **link** | Home-distance plus gap tolerance is a sound baseline. Improve: time-aware home, cross-user events, include albummed assets, persist results |
| People merge and face review | **Link** | Human-in-the-loop UI we need not rebuild (wait for the v4 fix to be released). Learn: embedding similarity as a merge hint, ideally using several faces per person |
| Missing locations, date offset | **Link** | Lets users fix metadata that our moments depend on. We may separately suggest locations from neighbouring photos |
| Analytics, heatmap | **Ignore** (link if wanted) | Not on our path |
| Rewind | **Learn** | Recap contents are a useful checklist; ours should come from moments and ratings. Remotion has its own licence terms: check before choosing it |
| Workflows | **Learn** and interoperate | Users can automate on our tags and ratings. **Call** the webhook only as an opt-in "run after indexing" hook |
| Find | **Learn** | Model parses the query, Immich does the search, no library data sent. Fits our privacy stance |
| Duplicate and cleanup finders | **Ignore** | Immich provides duplicate detection itself |
| Share links, imports | **Ignore** | Out of scope |

## Open items

- Run a current release against a test Immich v4 instance with non-production data, and check which pages work.
- Re-check for a release containing PR #365.
- Confirm that a tag or rating write makes an asset visible to the "updated asset" workflow trigger.
