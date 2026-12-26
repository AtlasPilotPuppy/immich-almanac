# Almanac

Read `docs/architecture.md` and `docs/roadmap.md` first, then the spec in `docs/pipeline/` for the
stage you are building. If the code and a spec disagree, say so and fix one of them.

- Test: `.venv/bin/python -m pytest prototype`; integration tests need the testbed
  (`docs/development.md`). Never develop or test against a live Immich.
- Writes to Immich go only through the publisher, are recorded first, and can be undone.
- Model calls go only through `models.Gateway`. The one exception is `eval/benchkit`, which may
  only send public benchmark photos and family moments a person approved on its review page.
- Keys exist only in the worker (`almanac work`). `build` and `serve` read Immich and must never need one.
- A group's pool holds only photos every member already sees in Immich (`docs/decisions/0005`).
- `web/` holds the pages (Next.js as plain files, shadcn/ui, Recharts): `npm run build` there, then `almanac serve`. Its `AGENTS.md` says where Next's own docs are.
- `contracts/` is shared with the future Rust port: change it deliberately, with a new migration.
- The repository will be public: no personal data, names, hostnames, host paths or library
  statistics. Deployment notes go in `local/`.
- Reuse code from MIT, BSD or Apache projects with attribution. GPL and AGPL: ideas only.
