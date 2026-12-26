# 0002: One publisher, two backends (API and SQL)

**Status:** accepted (2026-12-25)

Administrators cannot create stacks, ratings or memories for other users through the API, so
covering a whole server needs direct SQL. Where a user supplies an API key, the API is preferred:
it emits application events and writes XMP sidecars.

`deploy/testbed/probe_sql_writes.py` showed on Immich 4.0.0 that SQL-written stacks, albums,
memories, ratings and archive changes are returned by the REST API and delivered by the sync
stream, and that deleting stacks and albums reaches clients as deletions.

Trip albums use the API only: one member's key makes the album and Immich lets its owner add the partners' photos and
invite them. `deploy/testbed/probe_albums.py` shows this, crash recovery and undo.

**Not covered:** appearance in the web and mobile apps; live updates of an open page; sidecars
(SQL writes none). Immich documents no stable schema contract, so the SQL backend refuses to run
on a version that has not passed the probe.
