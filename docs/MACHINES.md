# Machines

| Machine | What | Role | Test workers |
|---|---|---|---|
| A (this one) | Windows, Python 3.14 | product lead, coordinator, executors, integrator | cores − 2 |
| B | macOS, Python 3.10 (the kit's floor) | the suites on 3.10 | cores − 2 |

Notes from the setup: the kit has no app and no browser suite; its gate is its unittest suites on both Pythons.

**Rules:** one browser suite per machine at a time (its own lock); browser tests draw on the GPU where the machine has one (a red seen only on a GPU is rerun alone in software before it counts, and listed in `docs/QUESTIONS.md`); every machine is kept busy: the coordinator's heartbeat starts a lane on an idle one.

