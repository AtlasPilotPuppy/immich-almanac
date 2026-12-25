# Immich v4.0.0 REST API, as Almanac uses it

Source: the `v4.0.0` tag of `immich-app/immich` (commit `5442733`). All paths below are relative to that
repository. "Spec" means `open-api/immich-openapi-specs.json`. Endpoint paths are relative to `/api`.

Everything here comes from reading code. No request was sent to a server, so treat runtime behaviour as
**unverified** until it has been exercised against the testbed.

## Authentication, permissions and ownership

- An API key belongs to one user and can only be created for the caller (`POST /api-keys`). Requests are
  checked twice: the key must carry the route's permission (spec field `x-immich-permission`;
  `server/src/services/auth.service.ts`, `authenticate`), then the user must have access to each ID
  (`server/src/utils/access.ts`).
- An admin key does **not** give access to other users' assets. No access rule in `access.ts` has an admin
  bypass. Writing for all users therefore needs one key per user, or the SQL writer.
- "Owner only" below means the rule calls only `checkOwnerAccess`. Partner sharing and shared albums do not
  help.

| Action | Who may do it (`utils/access.ts`) |
|---|---|
| `asset.update`, `asset.delete` | asset owner only |
| `asset.read`, `asset.view` | owner, shared-album member, or partner |
| `asset.share` (add to an album) | owner (not locked), shared-album member, or partner |
| `stack.read/update/delete` | stack owner only; `POST /stacks` needs `asset.update` on every asset |
| `album.update`, `albumAsset.create/delete` | album owner or shared editor |
| `album.delete` | album owner only |
| `memory.read/update/delete` | memory owner only |
| `tag.*` | tag owner only |
| `person.read/update` | a role on that person (`requirePersonAccess`) |

`requireAccess` fails the whole request (HTTP 400) if any one ID is not allowed. Some services use
`checkAccess` instead and silently drop disallowed IDs; this is noted per endpoint.

## Size limits

- JSON request bodies are limited to 10 MB (`server/src/app.common.ts`, `json({ limit: '10mb' })`).
- Most ID arrays have no `maxItems` in their DTOs (`server/src/dtos/*.dto.ts`). Database access is chunked
  at 65,500 parameters in many repository methods (`DATABASE_PARAMETER_CHUNK_SIZE`,
  `server/src/decorators.ts`), but not all of them. `StackRepository.create` is not chunked.
- Recommended client batch: 1,000 IDs or fewer. This is our choice, not an Immich limit.
- Explicit limits: search `size` 1 to 1000; `POST /tags/assets/search` at most 10,000 asset IDs.

## Sidecar writing (read this before writing metadata)

Changing `description`, `dateTimeOriginal`, `latitude`, `longitude`, `rating` or tags queues a
`SidecarWrite` job (`services/asset.service.ts`, `update` / `updateAll`; `services/metadata.service.ts`,
`handleTagAsset`). The job (`handleSidecarWrite`):

1. Takes only the properties listed in `asset_exif.lockedProperties`.
2. Writes them to the existing sidecar, or to `<originalPath>.xmp` next to the original file.
3. Removes those properties from `lockedProperties`.

Then a metadata extraction is queued with `source: 'sidecar-write'` (`services/job.service.ts`), which
re-reads the original plus the sidecar.

Consequences:

- **The API path writes files into the library.** `rating` ends up in an XMP file beside the photo. With a
  read-only external library the write is expected to fail (unverified).
- **`rating: -1` appears not to survive.** The API accepts it (`dtos/asset.dto.ts`), but extraction maps any
  value outside 1 to 5 to `null` (`services/metadata.service.ts`, `validateRange(exifTags.Rating, 1, 5)`),
  and the lock that would protect it has just been removed. Verify in the testbed; do not rely on `-1` as a
  persistent "rejected" marker.
- `rating: 0` is rejected. `null` clears the rating and is written to the sidecar as `0`.
- `isFavorite`, `visibility`, stacks, albums and memories write no sidecar.

## Stacks

Controller `server/src/controllers/stack.controller.ts`, service `services/stack.service.ts`.

| Method and path | Request | Permission | Notes |
|---|---|---|---|
| `GET /stacks?primaryAssetId=` | query | `stack.read` | Own stacks only, with full assets. No pagination. |
| `POST /stacks` | `{ assetIds: uuid[] }`, min 2 | `stack.create` | First ID becomes primary. |
| `GET /stacks/{id}` | | `stack.read` | |
| `PATCH /stacks/{id}` | `{ primaryAssetId? }` | `stack.update` | New primary must already be a member. |
| `DELETE /stacks/{id}` | | `stack.delete` | Unstacks; assets are kept. |
| `DELETE /stacks` | `{ ids }` | `stack.delete` | Bulk unstack. |
| `DELETE /stacks/{id}/assets/{assetId}` | | `stack.update` | Refuses to remove the primary. |

Merge behaviour (`repositories/stack.repository.ts`, `create`): if one of the given IDs is the **primary** of
an existing stack, that whole stack is merged into the new one and deleted. A given ID that is a non-primary
member of another stack is simply moved, which can leave the old stack with a single asset.

## Albums

`controllers/album.controller.ts`, `services/album.service.ts`, `dtos/album.dto.ts`.

| Method and path | Request | Permission | Notes |
|---|---|---|---|
| `GET /albums` | query `id, name, assetId, isOwned, isShared` | `album.read` | No pagination. |
| `POST /albums` | `{ albumName, description?, assetIds?, albumUsers?: [{userId, role}] }` | `album.create` | Disallowed assets are silently dropped. First asset becomes the thumbnail. |
| `GET /albums/{id}` | | `album.read` | |
| `PATCH /albums/{id}` | `{ albumName?, description?, albumThumbnailAssetId?, isActivityEnabled?, isPinned?, order? }` | `album.update` | Thumbnail must be in the album. |
| `DELETE /albums/{id}` | | `album.delete` | |
| `PUT /albums/{id}/assets` | `{ ids }` | `albumAsset.create` | Per-ID result: `duplicate`, `no_permission`. |
| `DELETE /albums/{id}/assets` | `{ ids }` | `albumAsset.delete` | |
| `PUT /albums/assets` | `{ albumIds, assetIds }` | `albumAsset.create` | Many-to-many add. |
| `PUT /albums/{id}/users` | `{ albumUsers: [...] }` | `albumUser.create` | Cannot add a second owner. |
| `PUT` / `DELETE /albums/{id}/user/{userId}` | `{ role }` / none | `albumUser.update` / `.delete` | |

Creating a shared album, inviting a user, and adding assets emit `AlbumInvite` / `AlbumUpdate` events, which
become user notifications (`services/notification.service.ts`). Expect notification noise on backfill.

## Memories

`controllers/memory.controller.ts`, `services/memory.service.ts`, `dtos/memory.dto.ts`.

| Method and path | Request | Permission |
|---|---|---|
| `GET /memories` | query `id, type, for, isSaved, isTrashed, isUpcoming, order, page, size` | `memory.read` |
| `GET /memories/statistics` | same | `memory.statistics` |
| `POST /memories` | `{ type, data: {year, personId?, personName?}, memoryAt, assetIds?, isSaved?, seenAt?, showAt?, hideAt? }` | `memory.create` |
| `GET /memories/{id}` | | `memory.read` |
| `PATCH /memories/{id}` | `{ isSaved?, seenAt?, memoryAt? }` | `memory.update` |
| `DELETE /memories/{id}` | | `memory.delete` |
| `PUT /memories/{id}/assets` | `{ ids }` | `memoryAsset.create` |
| `DELETE /memories/{id}/assets` | `{ ids }` | `memoryAsset.delete` |

- **Only two types exist: `on_this_day` and `birthday`** (`MemoryType`, `server/src/enum.ts`). There is no
  title field. Clients build the title from the type and `data` (`web/src/lib/utils.ts`, `memoryLaneTitle`;
  `mobile/lib/presentation/widgets/memory/memory_title.widget.dart`). A "Trip to X" memory cannot be named.
- Only the caller's **own** assets are attached; others are silently dropped (`checkAccess` with
  `asset.update`).
- Unsaved memories are deleted by nightly cleanup once older than 30 days, and non-timeline assets are
  removed from all memories (`repositories/memory.repository.ts`, `cleanup`). Set `isSaved: true` to keep one.
- Listing hides assets that show a hidden person, and drops memories with no visible assets (`search`).

## Assets: rating, favourite, archive

`controllers/asset.controller.ts`, `services/asset.service.ts`, `dtos/asset.dto.ts`.

| Method and path | Request | Permission |
|---|---|---|
| `GET /assets/{id}` | | `asset.read` |
| `PATCH /assets/{id}` | `{ isFavorite?, visibility?, dateTimeOriginal?, latitude?, longitude?, rating?, description?, livePhotoVideoId? }` | `asset.update` |
| `PATCH /assets` (bulk, 204) | the same fields except `livePhotoVideoId`, plus `{ ids, duplicateId?, dateTimeRelative?, timeZone? }` | `asset.update` |

- Both are owner only. Latitude and longitude must be sent together. Bulk updates use `PATCH` in v4.
- `rating` is `-1`, `1` to `5`, or `null` (see the sidecar caveat above).
- `visibility` is `timeline`, `archive`, `hidden` or `locked` (`AssetVisibility`). Archiving is
  `{ ids, visibility: "archive" }`. `hidden` is used for live-photo video parts. `locked` also removes the
  assets from all albums.
- Archiving a stack's primary leaves the stack without a visible timeline entry (inferred from the
  `withStacked` filter in `repositories/asset.repository.ts`; unverified). Re-point the primary first.

## Asset metadata (private key/value store)

| Method and path | Request | Permission |
|---|---|---|
| `GET /assets/{id}/metadata`, `GET .../{key}` | | `asset.read` |
| `PUT /assets/{id}/metadata` | `{ items: [{key, value: object}] }` | `asset.update` |
| `DELETE /assets/{id}/metadata/{key}` | | `asset.update` |
| `PUT /assets/metadata` (beta) | `{ items: [{assetId, key, value}] }` | `asset.update` |
| `DELETE /assets/metadata` (beta) | `{ items: [{assetId, key}] }` | `asset.update` |

Stored in `asset_metadata` as JSONB; no sidecar. Duplicate `(assetId, key)` pairs in one request are
rejected. Almanac keeps its working data in its own schema; this store is only useful for small values that
clients should see.

## Tags

`controllers/tag.controller.ts`, `services/tag.service.ts`.

| Method and path | Request | Permission |
|---|---|---|
| `GET /tags`, `GET /tags/{id}` | | `tag.read` |
| `POST /tags` | `{ name (no "/"), parentId?, color? }` | `tag.create` |
| `PUT /tags` | `{ tags: ["Parent/Child"] }` (upsert paths) | `tag.create` |
| `PATCH /tags/{id}` | `{ name?, color? }` | `tag.update` |
| `DELETE /tags/{id}` | | `tag.delete` |
| `PUT` / `DELETE /tags/{id}/assets` | `{ ids }` | `tag.asset` |
| `PUT` / `DELETE /tags/assets` | `{ tagIds, assetIds }` (disallowed IDs dropped) | `tag.asset` |
| `POST /tags/assets/search` | `{ assetIds }`, 1 to 10,000 | `tag.read` |

Every tagged or untagged asset gets `asset_exif.tags` rewritten and a sidecar job queued, one asset at a
time. Tagging a large library through the API writes an XMP file per tagged asset.

## People

`controllers/person.controller.ts`. The API `id` of a person is the `personGroupId`
(`dtos/person.dto.ts`, `mapPerson`); names and birth dates are per viewing user.

| Method and path | Permission |
|---|---|
| `GET /people` (paged; `withHidden, closestPersonId, sharedById, sharedWithId, ...`) | `person.read` |
| `GET /people/{id}`, `GET /people/{id}/statistics` | `person.read` / `person.statistics` |
| `POST /people`, `PUT /people`, `PATCH /people/{id}` | `person.create` / `person.update` |
| `POST /people/merge` (`/people/{id}/merge` is deprecated) | `person.merge` |
| `GET`, `PUT`, `DELETE /people/users` (beta; share a person with another user) | `person.read` / `person.update` |
| `GET /faces?id=<assetId>` | `face.read` |

Almanac only needs to read people.

## Search

`controllers/search.controller.ts`, `dtos/search.dto.ts`, `services/search.service.ts`. All need
`asset.read` unless noted. Results cover the caller plus partners who are shown in the timeline
(`getUserIdsToSearch`).

| Method and path | Use |
|---|---|
| `POST /search/metadata` | Filtered listing. `size` up to 1000, default 250. New shape: `filter`, `orderBy`, `cursor`; the flat fields (and `page`) are deprecated and cannot be mixed with it. `withExif`, `withPeople`, `withStacked`. |
| `POST /search/smart` | CLIP search by `query` or `queryAssetId`. `size` up to 1000, default 100; same `filter` / `cursor` shape. |
| `POST /search/random` | Random sample with filters. |
| `POST /search/statistics` | Count (`asset.statistics`). |
| `GET /search/places`, `/cities`, `/suggestions`, `/explore` | Place names and filter values. |
| `GET /search/person` | Person by name (`person.read`). |

Search does not return embeddings or distances. Clustering needs direct database reads.

## Jobs and queues

| Method and path | Request | Permission |
|---|---|---|
| `POST /jobs` (admin) | `{ name }`: e.g. `memory-create`, `memory-cleanup`, `tag-cleanup` (`ManualJobName`) | `job.create` |
| `GET /jobs`, `PUT /jobs/{name}` (admin, deprecated) | `{ command, force? }` | `job.read` / `job.create` |
| `GET /queues`, `GET /queues/{name}` (admin, alpha) | | `queue.read` |
| `PUT /queues/{name}` (admin, alpha) | `QueueUpdateDto` | `queue.update` |
| `POST /assets/jobs` | `{ assetIds, name: refresh-faces \| refresh-metadata \| regenerate-thumbnail \| transcode-video }` | `job.create`, plus `asset.update` on each asset |

There is no public endpoint to enqueue a custom job. Queue status is useful for waiting until smart search,
face recognition and metadata extraction are idle before processing new assets.

## Sync

`POST /sync/stream`, `GET/POST/DELETE /sync/ack` (`sync.stream`, `syncCheckpoint.*`) are the mobile app's
change feed. **They reject API keys** ("Sync endpoints cannot be used with API keys",
`services/sync.service.ts`, `sessionOrThrow`). Almanac cannot use them with a key; incremental processing
should read `updateId` / `updatedAt` from the database, or use `updatedAt` filters in search.

## Other

- `GET/DELETE /duplicates`, `POST /duplicates/resolve` (alpha): see `immich-capabilities.md`.
- Workflows (`/workflows`, `/plugins`): see `immich-capabilities.md`.
- Some `PATCH` routes also have hidden `PUT` aliases marked for removal in v5 (for example
  `controllers/stack.controller.ts`). Use `PATCH`.

## Choosing a write path

| Need | API with user key | SQL writer |
|---|---|---|
| Stacks, albums, memories, favourite, archive | Yes | Yes |
| Users without a key | No | Yes |
| Rating without creating XMP sidecars | No | Yes (lock the property) |
| Live UI refresh, notifications, workflow triggers | Yes | No |
| Supported across Immich upgrades | Mostly | No: tied to the schema version |
