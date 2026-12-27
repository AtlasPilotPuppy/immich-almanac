-- Two logins in Immich's database. Run once as its superuser, after a look at the Immich version (this is for 4.0):
--   psql -v ON_ERROR_STOP=1 -v read=... -v write=... -d immich -f roles.sql
-- Almanac's own tables are in a database of their own, see compose.yml and init-db.sh.
-- A dump of Immich's database names these logins in its GRANTs: create them before restoring one elsewhere, or ignore those errors.

-- almanac_ro reads. No password hashes, PIN codes, mail addresses, API keys or keys of shared links.
CREATE ROLE almanac_ro LOGIN PASSWORD :'read';
ALTER ROLE almanac_ro SET default_transaction_read_only = on;
-- almanac_rw also names faces and gives stars and tags (db_write in the settings). It cannot change, add or delete a photo, album or person.
-- Leave it out if you do not want that.
CREATE ROLE almanac_rw LOGIN PASSWORD :'write';

GRANT USAGE ON SCHEMA public TO almanac_ro, almanac_rw;
GRANT SELECT (id, name, "deletedAt", "isAdmin", "clusterGroupId") ON public."user" TO almanac_ro, almanac_rw;
GRANT SELECT (id, "userId", type, "albumId", "createdAt", "expiresAt", "allowUpload") ON public.shared_link TO almanac_ro, almanac_rw;
GRANT SELECT ON public.geodata_places, public.asset, public.asset_exif, public.asset_file, public.asset_face, public.face_search, public.smart_search, public.asset_ocr, public.person,
  public.stack, public.album, public.album_asset, public.album_user, public.memory, public.memory_asset, public.partner, public.version_history,
  public.tag, public.tag_asset, public.tag_closure TO almanac_ro, almanac_rw;

GRANT UPDATE (name) ON public.person TO almanac_rw;
GRANT UPDATE (rating, tags, "lockedProperties") ON public.asset_exif TO almanac_rw;
GRANT INSERT ("userId", value, "parentId") ON public.tag TO almanac_rw;
GRANT INSERT ON public.tag_closure TO almanac_rw;
GRANT INSERT, DELETE ON public.tag_asset TO almanac_rw;
