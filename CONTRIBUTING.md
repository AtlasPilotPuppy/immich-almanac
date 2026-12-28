# Contributing

Ideas and problems are welcome as issues, small changes as pull requests. For something larger, open an issue first: the specs in [docs/pipeline](docs/pipeline/)
say what is planned, and code and spec should agree.

- Set up and test: [development](docs/development.md). Never develop against a live Immich; the test environment makes its own.
- Before a pull request: `deploy/testbed/suite.sh` (or `python -m pytest prototype eval` with a test database), `deploy/check-private.sh`, and in `web/`: `npx tsc --noEmit`, `npm run lint`, `npm run build`.
- No real names, photos, places, hostnames or library numbers in code, tests, docs or issues. Invent them.
- A new table or column is a new migration in `contracts/migrations`, with its way back.
- Code from MIT, BSD or Apache projects may be used with credit. From GPL and AGPL projects, Immich included, only ideas.
- Nothing new may leave the server, or be written into Immich, without a setting that says so.
