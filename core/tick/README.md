# tick: what is due happens by itself

`kit tick once` runs every 5 minutes from the machine's timer, and right after `ready`, a review, the end of a gate, a merge, `mode` and `resume`. It reads the records, the sessions and `main`, and does what is due. No model runs in it.

| Command | Does |
|---|---|
| `kit tick once` | one tick; one line per act, or `TICK nothing`. While another runs: `TICK busy`, and that one looks once more |
| `kit tick mode <rule\|all> off\|live` | `off` (also a rule nobody named): the rule is not asked |
| `kit tick resume <id>\|main` | ends a stop; what failed is tried afresh |

| Rule | Does |
|---|---|
| `breaker` | failed twice, 2 red gates, 2 reviews with changes, no work after a reminder: stops the batch, tells the coordinator once, with the batches that wait behind it. After a resume each new gate, review or idle turn counts anew. With no coordinator's chat open, the next one that opens is told. So does a record that cannot be read, until the file is good |
| `breaker`, the owner's stop | who presses stop in a session that owes a step stops its batch, and no chat is told. Nothing wakes it until they write in that session or `kit tick resume` comes. `Now.md` says so; a batch on other files goes on |
| `route` | a red gate, a review with changes, a conflict: to the builder |
| `merge`, `ship`, `regate`, `close` | merges a finished batch; gates and ships `main`; repeats a lost gate once; clears a merged batch away and tells the coordinator, all new ones in one message, with each wish that was not done or was replaced, and each that the builder took for a word that asks for nothing. With `ship` set to `request`: `ship` takes the server's `main` in first (`kit pull`), and with `merge` not live `close` tells of each batch that is ready to be sent |
| `open`, `start` | starts queued batches, and again one whose start was cut off with no builder in its lane; starts the role whose `on` in `roles.json` names the state, and wakes the reviewer again when `kit ready` found the report new since its review |
| (all) | an act refused with "not now" is asked again at each tick, and told once after 15 minutes |
| `idle` | who owes a step and ended its turn without it is reminded once, at the next tick; at the one after, `breaker` stops the batch. After 15 minutes each where that is not so sure: no session, a failed turn, the owner talks with it. A helper at work counts as work, a command of its own for 70 minutes. Who waits for the owner's answer (`kit ask --wait`, up to a day) is left alone by `idle` and `breaker` until its time or the answer; then all counts anew from there, with one more reminder (`facts.waited`, `facts.reminder`) |
| `planning` | whoever started a role for a file hears once that it ended without it; is their chat closed, the coordinator hears it, and with none open the next one that opens. Who stands at a used-up limit, or waits for a child that does, is left alone for 6 hours. A file that `product`, `architect` or `designer` wrote in the owner's own chat is told to the coordinator, once |
| `chats` | a builder whose job is at its gate or in review gets a ping before the provider forgets its chat, while that is cheaper; a role's chat over the owner's `context` is told once to end ([warm](../warm/README.md)) |
| `silent` | a message of the owner with no reply: one reminder, then a line in `Now.md` |
| `watch` | what stands still is told to the coordinator once, all that is new in one message ([watch](../watch/README.md)). It writes the watch's own two files, unlike the other rules |
| `moved` | `main` moved, also by a commit or a pull: `kit vault build --later` and `kit app kick`, each only where that part is set up and stands at another commit, and again after four hours while it still does; a build of the notes that broke off is told once, and so are notes that the owner and the docs both changed |
| `ask` | a question with a time limit (`until` in `.work/kit/asks.json`) that nobody answered: `taken_at` is written, and the chat that asked hears once that its pick holds, or the coordinator, with the question, where that chat is closed, however long ago: the clock opens no closed chat. With neither there nothing is taken. Each state of a question: the table on top of `rules/ask.py`. The record is read anew under the locks `answers` and `asks` first, and `answers` is held until the word is out: an answer, also one on its way, or a limit the owner took off, wins. A chat at work on the owner's words, or with a pop-up open to them, is waited for, 15 minutes at most. No `until`: it waits for the owner, however long |
| `habits` | every four hours `kit habits`, once a day `kit habits chat` of the coordinator's own session; their lines go to the coordinator, none: nothing. Both take half a minute and more, so they run beside the ticks (`kit tick apart`, which runs `habits` and no other command), one at a time, and the tick after their end passes on what they found |

**The usage limit** (`limit.py`): from `stop_at` percent on (95) the rule `open` starts nothing, what runs goes on to its end, and `Now.md` says why and until when. With `pace` on, the pacer's `SLOW`, `HOLD` and `LIMITED` do the same. The number comes from the pacer (`plugins/pacer/pacer.py` in OpenCode's folder), asked in the background every ten minutes at most; its answers stand in `.work/kit/limit.txt`. The weekly limit of one model counts when it is the builders' own. No pacer, or no answer for an hour: work goes on, and the page says so for one day; but a window that was full stays so until it begins anew, or until somebody deletes `limit.txt`, as the page then says. The first number after a gap is waited for, one tick long.

**A new rule** is a file in `rules/` with `RULE` and `look(batches, engine, now)`; the top of `run.py` has its shape. It only looks: no writing, no process but reading git; what must be written before the act is its `first`. Order: `ORDER` in `run.py`. Then add a case to `tests/cases.json`.

**What it remembers**, in `.work/kit/state.json`, is written by this part alone: `acts` (each key once, saved before and after the act), `stopped`, `mode`, `last_ok`, `last_error`. `tick.log` has every act with its time.

**When nothing happens:** `last_ok` older than 5 minutes means the timer is dead (`kit status`). `last_error` says what a tick could not do, and what the coordinator's session did not take after two tries. While the coding tool is closed no message is sent and nothing counts as failed. The same while `kit spawn` would refuse the table of roles, but the coordinator is told that once.

`kit status` and `kit view` run in the tick's own process: they must not wait long, and nothing ends them after 5 minutes. `facts.py`: what the rules look at. Tests: `kit selftest tick`; `tests/test_tick.py` has the rules with stubbed commands, `tests/test_real.py` the real commands in a scratch project (`tests/project.py`), with a stand-in only for a part that is not there.
