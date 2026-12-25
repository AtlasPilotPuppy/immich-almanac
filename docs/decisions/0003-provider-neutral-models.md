# 0003: Model tiers sit behind our own interface; Fireworks is the default provider

**Status:** accepted (2026-12-25); models per task: [0004](0004-models-per-task.md).

Fireworks serves the vision-language tiers. It has no serverless image decision model, so T1 is
chosen by bake-off and may use another provider or a local model. Calls carry a schema, so
providers can be swapped without changing stages.
