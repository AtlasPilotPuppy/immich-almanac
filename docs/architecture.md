# Architecture

```
Immich Postgres ──read (almanac_ro)──┐          ┌── almanac schema: features, groups, jobs, ledger
previews (read-only mount) ──────────┼─> workers┤
immich-machine-learning (text embed) ┘          ├── model Gateway ──> Fireworks / others
                                                └── Publisher ──> Immich (API, else SQL)
```

## Components

| Component | Code | State |
|---|---|---|
| Immich source | `prototype/almanac/source` | built |
| Store and migrations | `store`, `contracts/migrations` | built |
| Job queue | `jobs` | built |
| Ledger and budget | `ledger` | built |
| Model gateway, Fireworks client | `models` | built; client not yet exercised against the live API |
| Publisher | `publish` | dry run only |
| Similarity, moments, quality | stubs | see `pipeline/` |

## Data flow

1. **Scan** pages through each owner's assets from the date floor and enqueues work.
2. **Local stages** compute hashes, scores, stacks, moments and trips into `almanac`.
3. **Cloud tiers** read those groups and write decisions back into `almanac`.
4. **Publish** turns decisions into `Change` records, validates them against live Immich state,
   and applies them. Nothing else writes to Immich.

Stages communicate only through the database, so each can be rerun or rewritten alone.

## Rules every component keeps

- Read originals never, previews only, except the print check.
- Never delete an asset. Never overwrite a rating, stack, name, album or date a person set.
- Every write is in the ledger before it happens and can be inverted.
- A short transaction per logical change: Immich's sync can skip rows from long transactions.
- A missing or corrupt file is reported and skipped, never fatal.

## Failure and resume

Jobs are idempotent by `(kind, key)` and leased. A killed worker's lease expires and another
picks the job up; after five attempts it is marked `dead` for a person to look at. Model calls are
cached by content hash, so a rerun does not pay twice. A call whose billing outcome is unknown
keeps its cost reservation.

## Prototype to production

Python now; Rust workers and a Node web UI later. Shared and language-neutral: SQL migrations,
JSON schemas, prompts and golden fixtures under `contracts/`. A Rust stage replaces a Python one
when it reproduces the fixtures. Because stages meet only in the database, they can move one at
a time.

## Resource limits

CPU inference only by default. Heavy runs take a CPU cap and low priority so Immich stays
responsive.
