# Immich v4.0.0 capabilities and database, as Almanac uses them

Source: the `v4.0.0` tag of `immich-app/immich` (commit `5442733`); paths are relative to it. Table and
column definitions were also compared with `\d+` output from a running PostgreSQL instance (schema only).

Read from the source. What Almanac uses of it was then tried in the test environment (`deploy/testbed/`); try anything else there
before using it on a real library.

## Database schema

Definitions are in `server/src/schema/tables/*.table.ts`. Column names are camelCase and must be quoted.
Most synced tables also have `createdAt`, `updatedAt` and `updateId`, which have defaults and are omitted
below.

### Read side

| Table | Columns we use |
|---|---|
| `user` | `id`, `deletedAt`, `clusterGroupId` |
| `asset` | `id`, `ownerId`, `type`, `originalPath`, `originalFileName`, `fileCreatedAt`, `localDateTime`, `visibility`, `deletedAt`, `status`, `isFavorite`, `isOffline`, `stackId`, `duplicateId`, `livePhotoVideoId`, `libraryId`, `checksum`, `thumbhash`, `width`, `height`, `isEdited` |
| `asset_exif` | `assetId`, `dateTimeOriginal`, `timeZone`, `latitude`, `longitude`, `city`, `state`, `country`, `make`, `model`, `lensModel`, `fNumber`, `focalLength`, `iso`, `exposureTime`, `exifImageWidth`, `exifImageHeight`, `fileSizeInByte`, `orientation`, `rating`, `description`, `tags`, `autoStackId`, `lockedProperties` |
| `asset_file` | `assetId`, `type` (`preview`, `thumbnail`, `fullsize`, `sidecar`, `encoded_video`), `path`, `isEdited` |
| `asset_job_status` | `assetId`, `metadataExtractedAt`, `facesRecognizedAt`, `duplicatesDetectedAt`, `ocrAt` |
| `smart_search` | `assetId`, `embedding` (`halfvec(N)`) |
| `asset_face` | `id`, `assetId`, `personGroupId`, `ownerId`, `boundingBoxX1/Y1/X2/Y2`, `imageWidth`, `imageHeight`, `isVisible`, `deletedAt`, `assetVisibility`, `assetDeletedAt` |
| `face_search` | `faceId`, `embedding` (`halfvec(512)`) |
| `person` | primary key (`ownerId`, `personGroupId`), `name`, `birthDate`, `isHidden`, `isFavorite` |
| `asset_ocr` | `assetId`, `text`, `x1..y4`, `boxScore`, `textScore`, `isVisible` |
| `ocr_search` | `assetId`, `text` |
| `geodata_places` | `name`, `admin1Name`, `admin2Name`, `countryCode`, `latitude`, `longitude` |

Notes:

- `N` in `smart_search.embedding` follows the configured CLIP model; Immich alters the column when the model
  changes (`repositories/database.repository.ts`, `setDimensionSize`; sizes in `server/src/constants.ts`).
  The v4.0.0 default, `ViT-B-16-SigLIP2__webli` (`dtos/config.dto.ts`), is 768. Read the type from
  `pg_attribute`; never hard-code it. Store the model name with every cached vector.
- Vector indexes use cosine distance (`<=>`), with VectorChord or pgvector HNSW
  (`server/src/utils/database.ts`). With VectorChord, Immich sets `vchordrq.probes` per transaction before
  searching (`repositories/search.repository.ts`).
- People are **not** keyed by a single person ID. A face points to a `person_group`, and each user has their
  own `person` row (name, birth date) for it. `person_group` belongs to a `cluster_group`, and each user has
  a `clusterGroupId`, so users in one cluster group appear to share face identities (inferred from the schema;
  verify). Join faces to names on `personGroupId` **and** `asset.ownerId`.
- Albums have no `ownerId`. The owner is the `album_user` row with `role = 'owner'`.
- `memory_asset` names its memory column `memoriesId`.

## Rules for a direct SQL writer

### Triggers (`server/src/schema/functions.ts` and table decorators)

| Trigger behaviour | What the writer must do |
|---|---|
| `updated_at()` sets `updatedAt` and `updateId` before `UPDATE` on `asset`, `asset_exif`, `stack`, `album`, `album_asset`, `album_user`, `memory`, `memory_asset`, `tag` | Nothing. Never set `updateId`. |
| Delete triggers write `*_audit` rows for `stack`, `memory`, `asset_metadata` (`pg_trigger_depth() = 0`), `album_asset`, `memory_asset` (`<= 1`), `album_user` | Nothing. Never write audit tables. Never disable triggers or use `session_replication_role = replica`. |
| `album_user_after_insert` bumps the album when a non-owner is added | Nothing. |
| `album_user_delete` deletes an album left with no owner | Never delete an owner's `album_user` row. |
| `asset_face_update_asset_state` copies `ownerId`, `visibility`, `deletedAt` to faces | Nothing. |

### Sync with clients

The mobile sync reads rows with `updateId` greater than its checkpoint and lower than a UUIDv7 made from
"now minus 1 ms" (`repositories/sync.repository.ts`, `sync-checkpoint.repository.ts`, `getNow`). `updateId`
is assigned when the row is written, not at commit. A long transaction can therefore commit rows that are
older than a checkpoint a client has already passed, and that client never receives them (inferred; verify).
**Keep write transactions short**: one stack, album or memory, or a few hundred rows, per transaction.

### What SQL cannot replicate

Services also emit events and cache invalidations (`resourceRepository.send`, `eventRepository.emit`,
`websocketRepository.clientSend`). After direct writes, open web sessions do not refresh until reload, and
no notifications or workflows fire.

### Safety rules

- Services enforce access, the database does not. The writer must check owners itself: a stack or memory
  holds only its owner's assets, and an album may hold another user's asset only if that user's sharing
  settings would have allowed it.
- Do not supply primary keys. `id` defaults to `uuid_generate_v4()`, and API response schemas expect UUIDv4
  (`dtos/stack.dto.ts`).
- Put nothing in `public`. Immich's drift check ignores extra tables and columns but not extra functions or
  constraints (`repositories/database.repository.ts`, `getSchemaDrift`). The restore path runs
  `DROP SCHEMA public CASCADE` (`services/database-backup.service.ts`), which would also drop foreign keys
  from `almanac` into `public`. Declare none, and reconcile orphaned rows in the application.
- Check the Immich version at startup and refuse to write to an unknown schema.

## SQL write recipes

Parameters are `$n`. Each recipe is one transaction. Record what was changed (and the previous value) in the
`almanac` schema so it can be undone.

### Stack

Mirrors `StackRepository.create` (`repositories/stack.repository.ts`). `$1` owner, `$2` asset IDs
(`uuid[]`, at least 2), `$3` primary ID (in `$2`).

```sql
BEGIN;
-- 1. Lock and validate. Expect exactly cardinality($2) rows, else roll back.
SELECT id, "stackId" FROM asset
 WHERE id = ANY($2) AND "ownerId" = $1 AND "deletedAt" IS NULL
   AND visibility IN ('timeline', 'archive')
 FOR UPDATE;
-- 2. Almanac policy (stricter than Immich): if any row above has a stackId that Almanac did not
--    create, roll back. That leaves user-made stacks alone.
-- 3. For Almanac's own stacks being replaced, add their other members to $2, then:
DELETE FROM stack WHERE "ownerId" = $1 AND "primaryAssetId" = ANY($2);
INSERT INTO stack ("ownerId", "primaryAssetId") VALUES ($1, $3) RETURNING id;   -- $4
UPDATE asset SET "stackId" = $4 WHERE id = ANY($2) AND "ownerId" = $1;
COMMIT;
```

- `primaryAssetId` is unique and has no `ON DELETE` action.
- Unstack: `DELETE FROM stack WHERE id = $1;` (the foreign key nulls `asset.stackId`).
- Change primary: `UPDATE stack SET "primaryAssetId" = $2 WHERE id = $1;` with `$2` a member.
- Never leave a stack with fewer than two members.

### Album

Mirrors `AlbumRepository.create`, `addAssetIds` and `AlbumService.addAssets`.

```sql
BEGIN;
INSERT INTO album ("albumName", description, "albumThumbnailAssetId", "order")
VALUES ($1, $2, $3, 'desc') RETURNING id;                         -- $4
INSERT INTO album_user ("albumId", "userId", role) VALUES ($4, $5, 'owner');
INSERT INTO album_asset ("albumId", "assetId")
SELECT $4, unnest($6::uuid[]) ON CONFLICT DO NOTHING;
COMMIT;
```

- Immich takes `order` from the owner's `albums.defaultAssetOrder` preference (`user_metadata`).
- Sharing: further `album_user` rows with role `viewer` or `editor`.
- Adding later: the same `album_asset` insert, plus
  `UPDATE album SET "updatedAt" = now(), "albumThumbnailAssetId" = coalesce("albumThumbnailAssetId", $2)
  WHERE id = $1;` (there is no trigger that bumps the album).
- Removing: `DELETE FROM album_asset WHERE "albumId" = $1 AND "assetId" = ANY($2);`
- Deleting: `DELETE FROM album WHERE id = $1;` (cascades).

### Rating with `lockedProperties`

Mirrors `updateAllExif` and `distinctLocked` (`repositories/asset.repository.ts`). `$1` rating (1 to 5),
`$2` asset IDs.

```sql
UPDATE asset_exif
   SET rating = $1,
       "lockedProperties" = nullif(
         array(SELECT DISTINCT unnest("lockedProperties" || ARRAY['rating']::varchar[])), '{}')
 WHERE "assetId" = ANY($2)
   AND rating IS NULL;   -- never overwrite; to revise our own, compare with the value Almanac recorded
```

- Metadata extraction upserts with `lockedPropertiesBehavior: 'skip'` (`services/metadata.service.ts`), so a
  locked rating is kept on rescan. Without the lock it is replaced by the file's value.
- No XMP file is written. A later `SidecarWrite` for the asset (for example after a user edits its
  description) writes all locked properties, including this rating, and then unlocks them.
- `rating` is a normal lockable property (`server/src/database.ts`, `lockableProperties`).
- If `asset_exif` has no row yet, wait for metadata extraction; do not insert one.

### Visibility: archive

Mirrors `AssetRepository.updateAll`. No sidecar, no lock.

```sql
UPDATE asset a SET visibility = 'archive'
 WHERE a.id = ANY($1) AND a."ownerId" = $2
   AND a.visibility = 'timeline' AND a."deletedAt" IS NULL AND NOT a."isFavorite"
   AND NOT EXISTS (SELECT 1 FROM stack s WHERE s."primaryAssetId" = a.id)
RETURNING a.id;          -- record these; undo sets them back to 'timeline'
```

The favourite and stack-primary conditions are Almanac policy. Archived assets are removed from memories by
the nightly cleanup, but stay in albums.

### Memory

Mirrors `MemoryRepository.create` and the fields `MemoryService.createOnThisDayMemories` sets.

```sql
BEGIN;
INSERT INTO memory ("ownerId", type, data, "memoryAt", "showAt", "hideAt", "isSaved")
VALUES ($1, 'on_this_day', jsonb_build_object('year', $2::int), $3, $4, $5, true)
RETURNING id;                                                     -- $6
INSERT INTO memory_asset ("memoriesId", "assetId")
SELECT $6, id FROM asset
 WHERE id = ANY($7) AND "ownerId" = $1 AND visibility = 'timeline' AND "deletedAt" IS NULL;
COMMIT;
```

- Immich sets `showAt` / `hideAt` to the start and end of one UTC day.
- `isSaved = false` rows are deleted 30 days after `createdAt`; `true` keeps them.
- Remove: `DELETE FROM memory WHERE id = $1;` (audit triggers handle sync).
- Do not invent `type` values: clients only know `on_this_day` and `birthday`.

### Tags (if needed)

`tag` is unique on (`userId`, `value`), where `value` is the full path. Each new tag also needs `tag_closure`
rows (`id_ancestor`, `id_descendant`): itself plus all ancestors (`repositories/tag.repository.ts`,
`insertTagWithClosures`). Then insert `tag_asset` (`assetId`, `tagId`), rewrite `asset_exif.tags` to the
asset's full list of tag values, and add `tags` to `lockedProperties` (`services/tag.service.ts`,
`updateTags`). `tag_asset` has no sync columns. A cleanup job deletes empty tags (`handleTagCleanup`;
schedule not verified).

**Through the API, tags get lost** (measured on 4.0.0, `deploy/testbed/probe_tags.py`, 150 photos each, five tags and stars). Each change queues `SidecarWrite`, which writes the XMP file, takes the lock off
`tags`, and has the file read again; `applyTagList` then replaces all tags of the photo with those from the file. When two of these overlap, an older list wins, for good.

| Way | Photos that kept all their tags |
|---|---|
| `PUT /tags/{id}/assets`, one call for each tag, then stars | 60 of 150 (43 in another try) |
| `PUT /tags/assets`, all in one call, then stars | 140 of 150 (146 in another try) |
| stars, then `PUT /tags/assets` | 148 of 150 |

So Almanac writes in the last way, looks again after 15 minutes, and puts back what is missing.

## Native features

### Duplicate detection

`services/duplicate.service.ts`, `repositories/duplicate.repository.ts`.

- Compares CLIP embeddings within one owner and one asset type; default `maxDistance` 0.01
  (`dtos/config.dto.ts`), so it finds near-identical files, not bursts or similar shots.
- **Skips stacked assets** (`Asset ... is part of a stack, skipping`, and `stackId is null` in the search).
  Stacking a photo takes it out of duplicate detection. It also skips hidden and locked assets.
- Groups are stored as `asset.duplicateId`. Resolving a group can merge albums and tags into a single keeper
  and trashes the others.

### Stacking

Manual only, plus stack copy on asset replacement. There is no automatic burst or similarity stacking in the
server: `asset_exif.autoStackId` is filled from burst metadata (`services/metadata.service.ts`,
`getAutoStackId`) but no v4.0.0 server code creates stacks from it (from a text search). It is a useful
high-confidence input for Almanac.

### Memories

The server generates `on_this_day` memories (up to 20 assets per past year for that calendar day,
`assetRepository.getByDayOfYear`) and `birthday` memories, a few days ahead (`services/memory.service.ts`). No trip, person-recap or highlight memories.

### Search, faces and places

CLIP smart search, metadata filters, OCR text filter, face recognition with per-user person names, and
offline reverse geocoding into `asset_exif.city/state/country`. There are no events, moments or trips, and no
image quality or aesthetic score in the schema.

### OCR

`PP-OCRv5_mobile` by default; results in `asset_ocr` and `ocr_search`. Useful for filtering screenshots,
receipts and documents without a paid model.

### Workflows and webhooks

`services/workflow-execution.service.ts`, `packages/plugin-core/`, `packages/plugin-sdk/`.

- Per-user workflows with triggers `AssetCreate`, `AssetMetadataExtraction`, `AssetOcrExtraction` and
  `AssetTagged`. A person-recognised trigger is commented out.
- Core steps filter by file name, date, type, location, EXIF, tag or OCR, then archive, lock, favourite, tag,
  add to album, or call a **webhook**.
- The webhook sends `{ type, trigger, data }` with one optional custom header
  (`packages/plugin-core/src/index.ts`). It is an optional "new asset" signal for Almanac. It is per user, is
  not fired for existing assets, and does not mean embeddings or faces are ready. Poll the database instead.
- No server-wide event stream or general outgoing webhook was found (limited search).

## Machine-learning service

`machine-learning/immich_ml/main.py`; client `server/src/repositories/machine-learning.repository.ts`.

- `GET /ping` returns `pong`. `POST /predict` takes `multipart/form-data`. Default port 3003
  (`immich_ml/config.py`). The route has no authentication, so keep it on a private network. The server's
  configured URLs are in `machineLearning.urls`.
- Form fields: `entries` (JSON string) and exactly one of `text` or `image` (file bytes).

CLIP text embedding:

```
POST /predict
entries = {"clip":{"textual":{"modelName":"<configured model>","options":{"language":"en"}}}}
text    = a photo of a birthday cake
```

```json
{ "clip": "[0.0123,-0.0456, ...]" }
```

The value is a **JSON-encoded string**, not an array (`models/transforms.py`, `serialize_np_array`). It can be
passed directly as a `halfvec` literal. `language` only matters for `nllb` models and may be omitted
(`models/clip/textual.py`).

CLIP image embedding: `entries = {"clip":{"visual":{"modelName":"..."}}}` with `image`; the response also has
`imageHeight` and `imageWidth`.

The model name must be the one that built `smart_search`, or distances are meaningless. Read it from the
server's system configuration. Loading a different model also uses extra memory on a shared ML host.

## Overlap with the Almanac plan

| Planned stage | Immich already provides | Almanac adds |
|---|---|---|
| Near-duplicates | CLIP duplicate groups, very strict | Looser clustering with time, place and faces |
| Burst stacks | Stack model and UI; `autoStackId` | Automatic creation and primary selection |
| Embeddings | `smart_search` for processed assets | Nothing to recompute; handle missing rows |
| People | Face clusters and names per user | Cross-user view, co-occurrence, recaps |
| Places | Reverse-geocoded city, state, country | Home detection, trips |
| Junk filtering | OCR text; screenshot workflow template | Focus and exposure scores |
| Quality rating | `rating` column and filters | The scores |
| Highlights | Albums | Selection and naming |
| Recaps | Two memory types | Recap content, as albums; memories only as dated "years ago" entries |

## Open questions to settle in the testbed

1. Do the SQL-written stacks, albums, memories and ratings reach an existing mobile client through sync?
2. What happens in the clients when a stack's primary is archived?
3. Does `rating = -1` survive an API write and the following metadata extraction? Code reading says no.
4. How does the API sidecar write behave on a read-only external library?
5. Do cluster groups give the same `personGroupId` across users as assumed?
6. Do extra keys in `memory.data` survive the API and mobile sync, or are they stripped?

## Shared links that are changed later (probed on 4.0.0, `deploy/testbed/probe_inbox.py`)
- `PATCH /shared-links/{id}` with `allowUpload` works on a link that is out: the address, download and metadata stay. It needs `sharedLink.update`; without it 403.
- An upload through a link without `allowUpload`, or whose album is gone, gives 401. A link can be made for an empty album.
- Deleting an album leaves its photos in the owner's library. One link opens one album, so a guest who looks at one and adds to another needs two.
