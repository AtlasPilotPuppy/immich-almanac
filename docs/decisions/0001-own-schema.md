# 0001: Almanac data lives in its own `almanac` schema in Immich's Postgres

**Status:** accepted (2026-12-25)

- Immich's schema drift check reads only `public` (see research/immich-capabilities.md).
- Immich's database backup therefore carries our data too.
- No foreign keys into `public`: a restore drops and recreates it. A reconcile step removes rows
  that point at assets which no longer exist.
