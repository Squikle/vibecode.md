# tick: what is due happens by itself

`kit tick once` runs every minute from the machine's timer, and right after `ready`, a review, the end of a gate, a merge, `mode` and `resume`. It reads the records, the sessions and `main`, and does what is due. No model runs in it.

| Command | Does |
|---|---|
| `kit tick once` | one tick; one line per act, or `TICK nothing`. While another runs: `TICK busy`, and that one looks once more |
| `kit tick mode <rule\|all> off\|live` | `off` (also a rule nobody named): the rule is not asked |
| `kit tick resume <id>\|main` | ends a stop; what failed is tried afresh |

| Rule | Does |
|---|---|
| `breaker` | failed twice, 2 red gates, 2 reviews with changes, no work after a reminder: stops the batch, tells the coordinator once. So does a record that cannot be read, until the file is good |
| `route` | a red gate, a review with changes, a conflict: to the builder |
| `ask` | removed tests without the owner's word: the coordinator asks |
| `merge`, `ship`, `regate`, `close` | merges a finished batch; gates and ships `main`; repeats a lost gate once; clears a merged batch away and tells the coordinator, all new ones in one message |
| `open`, `start` | starts queued batches, and again one whose start was cut off with no builder in its lane; starts the role whose `on` in `roles.json` names the state |
| (all) | an act refused with "not now" is asked again each minute, and told once after 15 minutes |
| `idle` | who owes a step and stands still for 15 minutes is reminded once |
| `silent` | a message of the owner with no reply: one reminder, then a line in `Now.md` |

**A new rule** is a file in `rules/` with `RULE` and `look(batches, engine, now)`; the top of `run.py` has its shape. It only looks: no writing, no process but reading git. Order: `ORDER` in `run.py`. Then add a case to `tests/cases.json`.

**What it remembers**, in `.work/kit/state.json`, is written by this part alone: `acts` (each key once, saved before and after the act), `stopped`, `mode`, `last_ok`, `last_error`. `tick.log` has every act with its time.

**When nothing happens:** `last_ok` older than 5 minutes means the timer is dead (`kit status`). `last_error` says what a tick could not do, and what the coordinator's session did not take after two tries. While the coding tool is closed no message is sent and nothing counts as failed. The same while `kit spawn` would refuse the table of roles, but the coordinator is told that once.

`kit status` and `kit view` run in the tick's own process: they must not wait long, and nothing ends them after 5 minutes. `facts.py`: what the rules look at. Tests: `kit selftest tick`; `tests/test_tick.py` has the rules with stubbed commands, `tests/test_real.py` the real commands in a scratch project (`tests/project.py`), with a stand-in only for a part that is not there.
