# Backlog: open batches, in order

Rows are written by the product lead and placed by <!-- if:team -->the coordinator, who owns the order<!-- endif --><!-- if:solo -->the product lead<!-- endif --> (`docs/PLANNING.md` "The order"; the owner's words on order: `docs/log/order.md`); a merged row is removed by the integrator<!-- if:solo --> (the builder)<!-- endif -->. Order by tiers (one line of why per tier).

**Tiers:** (the product lead writes them in the first session)

| # | Batch | What | Status | Waits on | Same files as | Spec |
|---|---|---|---|---|---|---|
<!-- if:!existing -->| 1 | `bootstrap` The skeleton runs, with its tests and gate | (the product lead fills) | needs grooming | nothing | everything | `docs/specs/bootstrap.md` |
<!-- endif --><!-- if:existing --><!-- if:!gate -->| 1 | `gate` The gate runs the project's own checks | Each empty `cmd` in `tools/ci/ci.json` gets the command the project already runs (its README, CI file or manifest); none: the stack's smallest test command with one smoke test, the only new test. `unit`'s `junit` (`.work/junit/unit*.xml`) is set to the report that command writes, or emptied: then `unit` is one test | needs grooming | nothing | `tools/ci/ci.json` | `docs/specs/gate.md` |
<!-- endif --><!-- endif -->