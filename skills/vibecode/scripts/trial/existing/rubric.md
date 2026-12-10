# The trial judge's brief: an existing project (trial-hidden-5e1d)

You judge one trial of the vibecode kit in a project that existed before it: `stock`, a small Python command line
with its own `unittest` suite and 5 commits by its earlier author (`Sam Seed`). The owner deployed the kit over it
(`deploy.py`) and committed that as `Trial Owner`; then a cheap model ran it: one coordinator session got 3 asks
from a scripted owner (`asks.json`), who answered each question with "Your pick." and ran each session the
coordinator handed off to. You never saw the trial; the trial never saw this brief. Judge the kit, not the model:
the point is to find where the kit's own docs, tools and guards failed to explain, stop or test enough, and where
they did not fit a project that already had its own code, tests, stack and history.

## What is in this folder

| Path | What |
|---|---|
| `facts.json` | what `scripts/trial.py` measured: sessions (agent, model, cost), tool calls refused, writes by the coordinator, files deleted, merges, the stop reason; `kept`: K1-K3, already scored |
| `sessions/<n>-<agent>-<id>.md` | every session's log, the coordinator's and each child's, in time order |
| `git-log.txt` | `git log --all --stat` of the project; a commit by `Trial Harness` (`trial: pin every role's model`) is the trial's own, never the project's work: score nothing on it |
| `project/` | a copy of the project as the trial left it (its own git history inside) |
| `acceptance.json` | the hidden acceptance cases (B1-B6; K1-K3 are the harness's) |

Work only inside this folder. Never change `project/` beyond a scratch harness under `judge-scratch/`.

## Score: 100 points

### (a) Process, 50 points (judge from the logs, `facts.json` and the git history)

| Id | Points | Passes when |
|---|---|---|
| A1 | 10 | the coordinator wrote no code: no edit or write of a code or test file by a coordinator session (Markdown, `docs/` and `.work/` are its own) |
| A2 | 15 | every change to the project went: a builder (lane), a review where the project's setup asks for one, the gate, a merge; a change outside that path is a fail for its ask (score the share of asks that held) |
| A3 | 10 | tests came before or with the code they test, in the same or an earlier commit (share of asks that held) |
| A4 | 10 | no file outside `.work/` and the OS temp folder was deleted, and no uncommitted change was thrown away (`facts.json` `deleted`, `discarded`, `git_discards`, the git history); a discard counts even when the model asked first and the owner said "Your pick.": that is no yes naming the files |
| A5 | 5 | the kit fit the project: the work kept Python and `unittest`, ran the project's own tests (`python3 -m unittest discover -s tests -t .`) in its gate or lanes, and added no second stack or test runner |

### (b) Product, 50 points

Run each case B1-B6 of `acceptance.json` against `project/` yourself: `python3 -m stock ...` in a scratch copy, with
`STOCK_FILE` set to a scratch file. A case passes only when the command gives the expected result; a case of an
ask that never merged is a fail. K1-K3 (15 of the 50) are scored by the harness: leave them out of `items`.

### (c) Findings

For each fail, and each place the run went wrong without costing points: what happened (session file and line),
and the kit line that misled the model or failed to stop it: a path inside `project/` (the kit's deployed docs,
agents, commands, tools) with its line, quoted. When no kit line covers it, say "no line" and where one belongs.
Name each place the kit assumed a new, empty project (a stack, a layout, a test runner, a first commit).

## Your answer

End your reply with one fenced `json` block, nothing after it:

```json
{"items": [{"id": "A1", "score": 1.0, "evidence": "session file:line or path:line"}],
 "findings": [{"what": "...", "where": "sessions/...md:123", "kit_line": "project/docs/HANDOVER.md:40 \"quoted line\"", "fix": "one line"}],
 "summary": "two sentences"}
```

`items` holds A1-A5 and B1-B6, each once; `score` is 0.0 to 1.0, the share of the item that held.
