# 0001: Almanac data lives in its own `almanac` schema in Immich's Postgres

**Status:** replaced (2026-12-27). Almanac has a Postgres of its own (`deploy/compose.yml`), with a backup of its own. The schema is still called
`almanac`, and the reasons against foreign keys still hold.

- Immich's schema drift check reads only `public` (see research/immich-capabilities.md).
- Immich's database backup therefore carries our data too.
- No foreign keys into `public`: a restore drops and recreates it. A reconcile step removes rows
  that point at assets which no longer exist.
