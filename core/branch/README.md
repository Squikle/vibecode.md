# branch: a batch from start to merged

| File | What |
|---|---|
| `cli.py` | `kit start`, `ready`, `check`, `review`, `merge`, `drop`, `batch` |
| `state.py` | the state of every batch and of `main`, computed from the records and git; writes nothing |

**`from branch import state`**

| Call | Gives |
|---|---|
| `batches()` | every batch, closed ones too, the oldest first |
| `of(id)` | one batch, `None` when there is none |
| `startable(id)` | may this queued batch start now |
| `queue()` | `{id: None or why it waits}` of every queued batch, the oldest first: `behind <id>: both touch <path>` or `no free slot of <n>` |
| `main()` | `red`, `running`, `covered`, `shipped`, `ship_error`; also `lost` (its last gate ended with no result), `head` and `since` of that gate, and `stop` |
| `OWES` | `{state: (role, command)}`, the table behind `owes`. Read the batch's own `owes`: in `checking` nobody owes a review at level `quick` |

**A batch**

| Key | What |
|---|---|
| `id`, `title`, `branch`, `tree`, `touch` | as in `batch.json` |
| `state`, `since` | the state and when it began |
| `below` | the state without the stop; the same as `state` when there is none |
| `head`, `mark` | the merged head, else the branch's, else the ready one, else `None`; `mark` is `-` then. `round <n>` comes with the planning flow |
| `base`, `round`, `level` | of the ready head; not ready: the start's base, 1, `None` |
| `owes` | `(role, command)` with id and head filled in, or `None`. In `checking` only while a review is owed |
| `asks` | removed tests the owner's yes does not cover |
| `review_owed` | no review at this head, and its level needs one |
| `stop` | the entry of `state.json` that holds now, or the file that cannot be read and its error |
| `batch`, `ready`, `gate`, `result`, `review`, `conflict`, `merged`, `closed` | the records, `None` when missing or of another head; `result` is the gate's own JSON |

- Ask `batches()` once per pass and give it to `queue(every)`: each `batches()` reads git and every record again.
- `"spawn": false` in `batch.json` (`kit start --no-spawn`): the batch takes no slot.
- **A record that cannot be read** is tried once more after 0.2 s, then stops its own batch, computed on each read. With an unreadable `kit/state.json` that is each open batch. In a closed batch it changes nothing.
- **`main()["stop"]`:** `{"why", "at"}` when `main-gate.json` cannot be read. `red` is unknown then: merge nothing. `lost` is true, so the next `kit check main` writes the file anew.
- **A stopped batch takes no builder slot:** only `building`, `red`, `changes` and `conflict` do.
- **`red` can come without a gate record** (`gate` is `None`): someone ran the gate by hand.
- `main-gate.json` `"done"`: the newest last.
