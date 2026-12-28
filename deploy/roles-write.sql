-- Optional: a second login that may also name faces and give stars, tags and captions, for everybody's photos (db_write in the settings). Leave it out if you
-- do not want that. It cannot change, add or delete a photo, an album or a person; it can take tags off photos, also those people gave themselves.
--   docker exec -i -e IMMICH_WRITE_PASSWORD immich_postgres psql -v ON_ERROR_STOP=1 -U postgres -d immich < deploy/roles-write.sql

\getenv write IMMICH_WRITE_PASSWORD
CREATE ROLE almanac_rw LOGIN PASSWORD :'write';

GRANT USAGE ON SCHEMA public TO almanac_rw;
GRANT SELECT (id, name, "deletedAt", "isAdmin", "clusterGroupId") ON public."user" TO almanac_rw;
GRANT SELECT (id, "userId", type, "albumId", "createdAt", "expiresAt", "allowUpload") ON public.shared_link TO almanac_rw;
GRANT SELECT ON public.geodata_places, public.asset, public.asset_exif, public.asset_file, public.asset_face, public.face_search, public.smart_search, public.asset_ocr, public.person,
  public.stack, public.album, public.album_asset, public.album_user, public.memory, public.memory_asset, public.partner, public.version_history,
  public.tag, public.tag_asset, public.tag_closure TO almanac_rw;
GRANT UPDATE (name) ON public.person TO almanac_rw;
GRANT UPDATE (rating, description, tags, "lockedProperties") ON public.asset_exif TO almanac_rw;
GRANT INSERT ("userId", value, "parentId") ON public.tag TO almanac_rw;
GRANT INSERT ON public.tag_closure TO almanac_rw;
GRANT INSERT, DELETE ON public.tag_asset TO almanac_rw;
