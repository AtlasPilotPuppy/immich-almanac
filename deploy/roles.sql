-- Almanac's login in Immich's database: it only reads. Run once as its superuser (this is for Immich 4.0), with the password in a variable:
--   docker exec -i -e IMMICH_READ_PASSWORD immich_postgres psql -v ON_ERROR_STOP=1 -U postgres -d immich < deploy/roles.sql
-- Almanac's own tables are in a database of their own, see compose.yml and init-db.sh.
-- A dump of Immich's database names this login in its GRANTs: create it before restoring one elsewhere, or ignore those errors.

-- No password hashes, PIN codes, mail addresses, API keys or keys of shared links. Rows are not limited: it sees the photos of everybody.
\getenv read IMMICH_READ_PASSWORD
CREATE ROLE almanac_ro LOGIN PASSWORD :'read';
ALTER ROLE almanac_ro SET default_transaction_read_only = on;

GRANT USAGE ON SCHEMA public TO almanac_ro;
GRANT SELECT (id, name, "deletedAt", "isAdmin", "clusterGroupId") ON public."user" TO almanac_ro;
GRANT SELECT (id, "userId", type, "albumId", "createdAt", "expiresAt", "allowUpload") ON public.shared_link TO almanac_ro;
GRANT SELECT ON public.geodata_places, public.asset, public.asset_exif, public.asset_file, public.asset_face, public.face_search, public.smart_search, public.asset_ocr, public.person,
  public.stack, public.album, public.album_asset, public.album_user, public.memory, public.memory_asset, public.partner, public.version_history,
  public.tag, public.tag_asset, public.tag_closure, public.activity TO almanac_ro;
