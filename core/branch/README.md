# branch: a batch from start to merged

| File | What |
|---|---|
| `cli.py` | the words of each command, `kit batch`; `kit merge` is not built |
| `start.py`, `drop.py` | a lane is made, linked, removed; the queue |
| `ready.py`, `review.py`, `check.py` | a commit is judged: refusals, verdicts, the gate in a process of its own |
| `state.py` | the state of every batch and of `main`, computed from the records and git; writes nothing |

**`from branch import state`**

| Call | Gives |
|---|---|
| `batches()` | every batch, closed ones too, the oldest first. Ask once per pass and hand it to `queue(every)`, `unmerged(every)` |
| `of(id)`, `startable(id)` | one batch or `None`; may this queued batch start now |
| `queue()` | `{id: None or why it waits}` of every queued batch, the oldest first |
| `unmerged()` | `{id: head}` of each closed batch whose branch holds commits `main` lacks. `kit batch` lists them as `NOT MERGED` |
| `main()` | `red`, `running`, `covered`, `shipped`, `ship_error`; also `lost` (its last gate ended with no result), `head` and `since` of that gate, and `stop` |
| `OWES` | `{state: (role, command)}`, the table behind `owes`. Read the batch's own `owes`: in `checking` nobody owes a review at level `quick` |

**A batch:** `id`, `title`, `branch`, `tree`, `touch` as in `batch.json`, its records under their names (`None` when missing or of another head), and

| Key | What |
|---|---|
| `state`, `since`, `below` | the state, when it began, and the state without the stop |
| `head`, `mark` | the merged head, else the branch's, else the ready one, else `None`; `mark` is `-` then |
| `base`, `round`, `level` | of the ready head; not ready: the start's base, 1, `None` |
| `owes` | `(role, command)` with id and head filled in, or `None` |
| `asks`, `review_owed` | removed tests the owner's yes does not cover; no review at this head though its level needs one |
| `stop` | the entry of `state.json` that holds now, or the file that cannot be read and its error |

- **A record that cannot be read** is tried once more after 0.2 s, then stops its own batch, computed on each read. With an unreadable `kit/state.json` that is each open batch. In a closed batch it changes nothing. A broken gate record is written anew by `kit check`.
- **`main()["stop"]`:** `{"why", "at"}` when `main-gate.json` cannot be read. `red` is unknown then: merge nothing. `lost` is true, so the next `kit check main` writes it anew. In it, `"done"` has the newest last.
- **Slots:** only `building`, `red`, `changes` and `conflict` take one; a stopped batch and one of `kit start --no-spawn` take none.
- **`red` can come without a gate record:** someone ran the gate by hand.
- **`kit check`** holds the lock `check-<id>-<sha8>` as long as it lives, and writes its end before it frees it.
- **`closed.json`** also holds the batch's `batch` and `merged` records: a closed batch costs one read.
- **`kit start` and `kit drop`** compare a lane that is there already, or the rest of one, with its commit before they touch it, whatever git's settings hide.
- **The tests take about 4 minutes** (over 150 s), one file after the other, on real repositories, links and processes.
