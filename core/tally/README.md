# tally: what it cost, how long it takes, who is at work

`kit tally cost`, `days`, `eta`, `now`, `since`, `value`; `kit tally --help` has every switch. It counts, asks no model and changes nothing.

**The one rule:** a number carries what is missing from it, in the same line. What is not known is `unknown`: no 0, no guess, no neighbour's value; but `value` reckons missing requests at what the others cost (last point).

| File | What |
|---|---|
| `cli.py` | arguments, `now` |
| `prices.py` | what one request costs, by its own size |
| `read.py` | the project's chats and requests, sums, words for numbers |
| `cost.py` | `cost` and `since` |
| `days.py` | the last days side by side |
| `live.py` | who is at work now |
| `merges.py` | what was merged, from git and the kit's records |
| `eta.py` | how long a job takes |
| `reviews.py` | what the reviews say |
| `value.py`, `worth.json` | is a role worth its cost, and the lines it is held against |

**For the window and other parts**
- `live.live()` -> `[{"role", "topic", "since", "context", "limit", "usd", "cached"}]`, a turn that runs in each. Also `id`, `money` (the words for the $, with what is missing: show these), `least` (the $ that are known), `unpriced` (models without a price), `trust` (models whose price is taken on trust), `seen`, `sure`, `asked`. `usd` is `None` as soon as one request is missing, and until the first one has a count.
- `live()` never waits for the coding tool. Is a chat silent for 120 s, a question runs in the background, at most once a minute. Until it is answered `sure` is false; `asked` says when the last answer was asked for. An answer older than 5 minutes no longer makes it true. `live(wait=20)` waits, as `kit tally now` does.
- `eta.eta(ids)` -> `[{"id", "low", "high", "from"}]` in hours; also `took` for a merged job, `began` for one that runs. Show `from` beside the hours: they are of any job here. `low` is `None` when it is not known, and `from` says why.
- Made to be asked every few seconds from one process that stays: it keeps what it read and reads only the rows a chat added since. Measured on a database of 3.2 GB with 16 agents at work: `live()` 0.5 to 3 s the first time, then 25 to 45 ms; `eta()` 0.7 s after a merge, then 2 ms; 14 MB of memory for both. One thread at a time.

**Money**
- The prices of `roles.models`: the kit's list with a project's own from `.kit/kit.json` laid over it. A kind of tokens without a price leaves the request without one. What a provider billed counts before the list.
- By the size of each request, read and written cache included: a model may cost more above a size.
- **A model without a price** is counted and named under the table. A sum that lacks requests stands as `>= $5.00, 3 missing`, one with nothing known as `unknown, 3 missing`. `read.money` makes this word for every command and for `live()`. A provider on this machine (`local`, `ollama`, `llama.cpp`, `lmstudio`) costs nothing.
- **A name from the owner's settings,** such as `my-model`, is looked up in the coding tool, at most once a day, and kept with its date in `.work/kit/tally-names.json`. So a request keeps the meaning its name had then. Before the first look, and between two looks that differ, nobody knows it: a price is taken, and the last line names the time and the model.
- On a subscription nothing is billed for each request. The money is then what the same work costs at list prices.

**What counts**
- **A chat** is this project's as `engine.chats` has it. A window counts a chat's requests in the window, not its whole life.
- **A compaction** costs money and tokens and is no step. **A request that was cut off** has no token count: it is missing from the sum, and is counted.
- **`NOT IN THE MESSAGES`:** the coding tool counts for each chat a little more than its messages hold (0.7 % over 7 days, seen 2026-12-22). A likely cause, not proven: about one request for each chat that grew past three quarters of its limit. Those tokens have no model and no time, so they have no money here; the line says how many, for the chats that began in the time asked for.
- **An hour at work** (`days`): an agent's steps with the pauses up to 90 s between them. Longer, or one call of over 90 s, is waiting: for a child, a test run, the owner.
- **A merge** is a commit with two parents on `main`'s first line, or one that the kit's `merged.json` names. A branch taken in with neither is not seen.

**`eta`**
- From the last 36 merges. `low` to `high` is what 6 of 10 of them took; under ten: no estimate. Tried on 668 merges of one project, each estimated only from those before it: 57 % lay inside, 21 % below, 22 % above.
- From `kit start` to the merge, once ten merges have the kit's records. Until then from the first commit to the merge, which leaves out the time before the first commit. `from` says which. The two are never mixed.
- A merged job is estimated from the merges before it, so its estimate can be held against what it took.
- Its size is not known, so every job gets the same range. Tried: the length of its spec and the files it names say nothing about the hours. Several jobs get no sum.

**`value`**
- `keep`: within its week's money and on the right side of its line. `trim`: one of the two fails. `may go`: both. `unknown`: too few to judge, too near the line, too much missing, or no line for it.
- A project's own lines: `.kit/worth.json`, `{"<role>": {"week": 100, "good": {"<what>": {"most": 1}}}}`. A role there replaces the kit's.
- "rounds until a yes" counts the reviews that asked for changes before the first yes.
- `$ a merge` counts each request for the project where the chat was at work then: the last folder that a tool call before it named (its path, its `workdir`, a path in its command). `.work/` says nothing; a removed lane counts by its `<project>-wt`. Money for other projects stands beside it.
- What nobody can place makes it a range, `$15.33 to $20.19`: a command that names two projects, or a chat that has named none yet. It is judged only when both ends lie on the same side of the line. Reading a brief in this project counts as work here, so it is rather too high.
- Missing requests are taken to cost what the others cost. `unknown` when that would cross the week's money or a line in $, or when more than one in ten is missing. A role without a line has no verdict; the kit has lines only for what it can measure.
