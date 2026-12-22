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
| `main()` | `red`, `running`, `covered`, `shipped`, `ship_error`; also `lost` (its last gate ended with no result), `head` and `since` of that gate |
| `OWES` | `{state: (role, command)}`; the command still holds `{id}` and `{head}` |

**A batch**

| Key | What |
|---|---|
| `id`, `title`, `branch`, `tree`, `touch` | as in `batch.json` |
| `state`, `since` | the state and when it began |
| `below` | the state without the stop; the same as `state` when there is none |
| `head`, `mark` | the merged head, else the branch's, else the ready one, else `None`; `mark` is `-` then |
| `base`, `round`, `level` | of the ready head; not ready: the start's base, 1, `None` |
| `owes` | `(role, command)` with id and head filled in, or `None`. In `checking` only while a review is owed |
| `asks` | removed tests the owner's yes does not cover |
| `review_owed` | no review at this head, and its level needs one |
| `stop` | the entry of `state.json` that holds now |
| `batch`, `ready`, `gate`, `result`, `review`, `conflict`, `merged`, `closed` | the records, `None` when missing or of another head; `result` is the gate's own JSON |

- Ask `batches()` once per pass and give it to `queue(every)`: each `batches()` reads git and every record again.
- `"spawn": false` in `batch.json` (`kit start --no-spawn`): the batch takes no slot.
- A missing key is a `KeyError` that names file and key.
