# Cost model

Per **100,000 images**, at list prices checked 2026-12-25. Token counts per image are
**unverified** until `deploy/probe_fireworks.py` and the bake-off have run.

| Tier | Assumption | USD |
|---|---|---|
| T1 | 55k stack primaries, hosted decision model, about 1,400 tokens each | 3-8 |
| T2 | 17k moments, 2,000 in / 400 out, Flex (Standard doubles it) | 4-9 |
| T3 | 2,000 calls, 4,000 in / 600 out | about 10 |
| T4 | 200 storylines, 8,000 in / 1,500 out | about 6 |
| **Total** | before retries, tuning and reasoning tokens | **about 25-35** |

A local T1 model removes the first row but needs hardware time. Set a budget at roughly twice
the projection; the ledger stops the run when it would be exceeded.
