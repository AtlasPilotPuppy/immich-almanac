-- Run once as a superuser against the Immich database:
--   psql -v ro_password=... -v app_password=... -d immich -f roles.sql
-- almanac_ro reads Immich. almanac_app owns the almanac schema and cannot touch public.
-- The SQL write backend will get its own narrowly granted role when it exists.
CREATE ROLE almanac_ro LOGIN PASSWORD :'ro_password';
GRANT USAGE ON SCHEMA public TO almanac_ro;
-- Column-level on "user": password hashes and PIN codes stay unreadable.
GRANT SELECT (id, name, "deletedAt", "isAdmin", "clusterGroupId") ON public."user" TO almanac_ro;
GRANT SELECT ON public.asset, public.asset_exif, public.asset_file, public.asset_face,
  public.face_search, public.smart_search, public.asset_ocr, public.person,
  public.stack, public.album, public.album_asset, public.album_user,
  public.memory, public.memory_asset, public.partner, public.version_history TO almanac_ro;
ALTER ROLE almanac_ro SET default_transaction_read_only = on;

CREATE ROLE almanac_app LOGIN PASSWORD :'app_password';
CREATE SCHEMA IF NOT EXISTS almanac AUTHORIZATION almanac_app;
ALTER ROLE almanac_app SET search_path = almanac;

-- PostgreSQL 15+ no longer lets every role create objects in public. Fail loudly if this
-- database still does (for example one upgraded with its old grants).
DO $$ BEGIN
  IF has_schema_privilege('almanac_app', 'public', 'CREATE') THEN
    RAISE EXCEPTION 'almanac_app can create in public: REVOKE CREATE ON SCHEMA public FROM PUBLIC';
  END IF;
END $$;
