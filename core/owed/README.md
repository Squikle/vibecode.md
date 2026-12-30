# owed: what the owner approved or asked for, until it is proved that they have it

Each order and each yes gets a box: one statement, the numbers of the messages it comes from, who has it, and what proves it. Nobody ticks a box. A program does once every proof holds, or the owner's own words do.

`kit owe` shows the list to everybody; `kit owe --day` is the one for the top of an answer, `kit owe --log` the numbers of the last days. The commands that change it (`add`, `load`, `to`, `proof`, `words`, `cause`, `drop`, `restore`) are the coordinator's: `kit owe --help`.

| Proof | Holds when |
|---|---|
| `lines:<file>` | each new wording stands in its file, and no old one does. The file: `{"from": "<commit>", "lines": [{"file", "old", "new"}]}`, `old` or `new` may be missing; `from` is the commit that the old ones were copied from. Compared letter by letter, but for spaces, curly quotes and long dashes |
| `job` | its job is merged and in the version they use, and its reviewer wrote `- box 7: done, <where>` in the review of the commit that went in, or the box's lines hold, or the owner said so |
| `answer:<question>` | the answer stands in what they typed or chose while the question was open |
| `word` | they typed that it is done |

- **What the owner types, code reads:** `box 4 done`, `box 4 6 done`, `drop box 4`, as a line of its own in a message newer than the box. Other words count once the coordinator points to them (`kit owe words`); the list shows them for a day.
- **A hand-in can leave no box behind.** `stand.left(batch)` gives the reasons, and `kit ready` refuses with them in a project whose `.kit/profile.py` says so:

  ```python
  def before_ready(batch):
      from owed import stand
      return stand.left(batch)
  ```

- **What had somebody and lost them** (a job dropped, handed in or merged without it, a row gone) goes to nobody but a question to the owner, with a plan and a price, until their answer is found.
- **Where a box stands is worked out at each look and stored nowhere.** Only `proved` is kept, with the day and the commit: from then on it is not looked at again, so a later rewording opens nothing.
- **Nothing here wakes a chat but the end of a check of the answers.** The coordinator gets one line, which it reads in a turn of its own, behind the one that runs or the next one; another one comes after it was at work: at once for something new, else every two hours.
- **A project with no box** has no list, no message and no refusal.

**The check of the coordinator's long answers** starts by itself where the project has the file `.kit/answers-check.md`: the order for the checker, with a line `from: <YYYY-MM-DD HH:MM>`. Without the file nothing is counted. Ten long answers that nobody has checked start one fresh `auditor` with a list of them. An answer counts as checked by a line of the checker's own last answer, `- <mark>: ok` or `- <mark>: <the find>`; with nothing behind the mark, or `not checked`, it comes again in the next list. Due for an hour and not started: `owed-check` stands on the page, with the reason.

| File | What |
|---|---|
| `book.py` | the list `.work/kit/owed.json`, its copy, its log |
| `proof.py` | the four proofs |
| `stand.py` | where a box stands, who may have it, what a hand-in leaves behind |
| `hear.py` | what the owner typed, and the messages that nobody sorted |
| `change.py`, `cli.py` | the coordinator's commands and what they refuse; their words |
| `look.py` | one look, with each look of the [watch](../watch/README.md) |
| `page.py` | the list, the one of the day, the page `.work/owed/owed.md` |
| `answers.py`, `start.py` | the check of the answers; how code starts an agent that has no job |

**In `.work/owed/`:** `owed.md` (made anew at each look), `owed.last.json` (the last good state, which `kit backup` takes along), `words.json` (the messages behind the boxes, keys masked), `log.jsonl` (15 days), `old.jsonl` (boxes closed over 30 days ago). In `.work/audit/answers/`: the lists and reports of the checks.

**Who calls is no guard:** a command refuses every chat but the coordinator's, and an agent that means to can get round that.

Tests: `kit selftest owed`, about 2 minutes, by a made clock and a made-up project.
